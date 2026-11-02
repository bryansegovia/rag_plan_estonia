"""Deterministic structural/provenance validation, not semantic entailment."""
from generation.contracts import parse_wire
from .contracts import FACETS, REQUIREMENT_KEYS
from .evidence_catalog import resolve


def failed(errors):
    return {'valid': False, 'errors': sorted(set(errors)), 'output': None,
            'semantic_support_verified': False}


def load(raw, keys, version):
    try:
        value = parse_wire(raw)
    except (ValueError, TypeError):
        raise ValueError('invalid_json')
    if type(value) is not dict or set(value) != set(keys) or value.get('schema_version') != version:
        raise ValueError('invalid_root_contract')
    return value


def strings(values, nonempty=False):
    return type(values) is list and (not nonempty or bool(values)) and all(type(x) is str and x.strip() for x in values) and len(values) == len(set(values))


def requirements(raw, question_payload):
    try:
        value = load(raw, ['schema_version', 'requirements'], 'phase32.requirements.v1')
        rows = value['requirements']
        if type(rows) is not list or not rows:
            raise ValueError('empty_or_invalid_requirements')
        segments = {s['segment_id'] for s in question_payload['question_segments']}
        ids, used = [], set()
        for row in rows:
            if type(row) is not dict or set(row) != REQUIREMENT_KEYS:
                raise ValueError('invalid_requirement_fields')
            if any(type(row[k]) is not str or not row[k].strip() for k in ['requirement_id', 'request']):
                raise ValueError('invalid_requirement_text')
            if any(row[k] is not None and (type(row[k]) is not str or not row[k].strip()) for k in FACETS if k != 'conditions'):
                raise ValueError('invalid_facet_type')
            if not strings(row['conditions']) or not strings(row['question_segment_ids'], True) or not set(row['question_segment_ids']) <= segments:
                raise ValueError('invalid_question_locators_or_conditions')
            ids.append(row['requirement_id']); used.update(row['question_segment_ids'])
        if len(ids) != len(set(ids)) or used != segments:
            raise ValueError('duplicate_requirements_or_uncovered_question_segments')
        return {'valid': True, 'errors': [], 'output': value, 'semantic_completeness_verified': False}
    except (ValueError, KeyError, TypeError) as exc:
        return failed([str(exc)])


def grounding(raw, frozen_requirements, payload, catalog):
    try:
        value = load(raw, ['schema_version', 'answerable', 'requirements', 'claims'], 'phase32.grounding.v1')
        if type(value['answerable']) is not bool or type(value['requirements']) is not list or type(value['claims']) is not list:
            raise ValueError('invalid_decision_arrays')
        expected = {r['requirement_id'] for r in frozen_requirements['requirements']}
        decisions = {}; resolved = {}
        def evidence(refs):
            if type(refs) is not list:
                raise ValueError('invalid_evidence_array')
            keys = []
            for ref in refs:
                loc = resolve(ref, payload, catalog)
                key = (loc['chunk_id'], loc['evidence_id'])
                if key in keys: raise ValueError('duplicate_locator')
                keys.append(key); resolved[key] = loc
            return set(keys)
        support = {}
        for row in value['requirements']:
            if type(row) is not dict or set(row) != {'requirement_id','status','evidence','missing_facets','claim_ids'}:
                raise ValueError('invalid_support_fields')
            rid = row['requirement_id']
            if type(rid) is not str or rid not in expected or rid in decisions:
                raise ValueError('missing_extra_or_duplicate_requirement')
            if row['status'] not in ['supported','insufficient','ambiguous','contradicted'] or not strings(row['missing_facets']) or not set(row['missing_facets']) <= set(FACETS) or not strings(row['claim_ids']):
                raise ValueError('invalid_support_status_or_facets')
            refs = evidence(row['evidence'])
            if row['status']=='supported' and (not refs or row['missing_facets']):
                raise ValueError('supported_without_evidence_or_with_missing_facets')
            if row['status']!='supported' and not row['missing_facets']:
                raise ValueError('insufficient_without_diagnostic_facets')
            decisions[rid] = row; support[rid] = refs
        if set(decisions) != expected:
            raise ValueError('missing_extra_or_duplicate_requirement')
        global_decision = all(r['status']=='supported' for r in decisions.values())
        if value['answerable'] != global_decision:
            raise ValueError('global_requirement_decision_mismatch')
        if not global_decision and (value['claims'] or any(r['claim_ids'] for r in decisions.values())):
            raise ValueError('partial_answer_not_allowed')
        if global_decision and not value['claims']:
            raise ValueError('accepted_without_claims')
        claims = {}
        for row in value['claims']:
            if type(row) is not dict or set(row) != {'claim_id','requirement_ids','text','evidence'}:
                raise ValueError('invalid_claim_fields')
            cid = row['claim_id']
            if type(cid) is not str or not cid.strip() or cid in claims or type(row['text']) is not str or not row['text'].strip():
                raise ValueError('invalid_or_duplicate_claim')
            rids = row['requirement_ids']
            if not strings(rids, True) or not set(rids) <= expected:
                raise ValueError('invalid_claim_requirements')
            refs = evidence(row['evidence'])
            if not refs or not refs <= set().union(*(support[r] for r in rids)) or any(not refs & support[r] for r in rids):
                raise ValueError('claim_evidence_support_mismatch')
            claims[cid] = row
        for rid, row in decisions.items():
            actual = {cid for cid,c in claims.items() if rid in c['requirement_ids']}
            if actual != set(row['claim_ids']) or global_decision and not actual:
                raise ValueError('requirement_claim_coverage_mismatch')
        return {'valid': True, 'errors': [], 'output': value,
                'resolved_citations': list(resolved.values()), 'semantic_support_verified': False}
    except (ValueError, KeyError, TypeError) as exc:
        return failed([str(exc)])
