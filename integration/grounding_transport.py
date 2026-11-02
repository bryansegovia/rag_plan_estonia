"""Avoid model-authored duplicate edges; retain the original grounded validator."""
from copy import deepcopy
import json
from generation.contracts import parse_wire


def transport_schema(full_schema, coverage_chunks=None):
    schema = deepcopy(full_schema)
    decision = schema['properties']['requirements']['items']
    diagnostic = decision['properties']['evidence']
    for key in ('evidence', 'claim_ids'):
        decision['properties'].pop(key)
        decision['required'].remove(key)
    decision['properties']['diagnostic_evidence'] = diagnostic
    if coverage_chunks:
        claim = schema['properties'].pop('claims')['items']
        claim['properties'].pop('claim_id')
        claim['required'].remove('claim_id')
        for key in ('text', 'numeric_bindings'):
            claim['properties'].pop(key)
            claim['required'].remove(key)
        schema['required'].remove('claims')
        schema['properties']['source_reviews'] = {
            'type': 'array', 'minItems': len(coverage_chunks), 'maxItems': len(coverage_chunks),
            'items': {'type': 'object', 'properties': {
                'chunk_id': {'type': 'string', 'enum': coverage_chunks},
                'relevance': {'type': 'string', 'enum': ['direct_proposal', 'context', 'other_scope', 'not_relevant']},
                'claims': {'type': 'array', 'items': claim}},
                'required': ['chunk_id', 'relevance', 'claims'], 'additionalProperties': False}}
        schema['required'].append('source_reviews')
    return schema


def validate(raw, full_schema, projection, original, catalog, coverage_chunks=None):
    from experiments.phase43r_recovery import validate as frozen_validate
    try:
        value = parse_wire(raw)
        transport_normalizations = []
        if coverage_chunks:
            if 'claims' in value:
                raise ValueError('overview_claims_must_be_nested_in_sources')
            review = value.pop('source_reviews', [])
            ids = [r['chunk_id'] for r in review]
            if len(ids) != len(coverage_chunks) or set(ids) != set(coverage_chunks):
                raise ValueError('incomplete_chunk_coverage_review')
            value['claims'] = []
            for row in review:
                if set(row) != {'chunk_id', 'relevance', 'claims'} or row['relevance'] not in ('direct_proposal', 'context', 'other_scope', 'not_relevant'):
                    raise ValueError('invalid_coverage_review')
                if value['answerable'] and row['relevance'] == 'direct_proposal' and not row['claims']:
                    raise ValueError('direct_proposal_omitted_from_answer')
                if row['relevance'] != 'direct_proposal' and row['claims']:
                    raise ValueError('nonproposal_source_has_claims')
                for claim in row['claims']:
                    if any(k in claim for k in ('claim_id', 'text', 'numeric_bindings')) or row['chunk_id'] not in {r['chunk_id'] for r in claim['evidence']}:
                        raise ValueError('source_claim_locator_mismatch')
                    from generation.phase323.evidence_catalog import resolve
                    quotes = [resolve(ref, original, catalog)['quote'] for ref in claim['evidence']]
                    # Extractive overview: no model-authored numbers or prose to repair.
                    text = '\n'.join(line for quote in quotes for line in quote.splitlines() if line.strip())
                    value['claims'].append({**claim, 'claim_id': f"c{len(value['claims']) + 1}",
                                            'text': text, 'numeric_bindings': []})
        expected = {r['requirement_id'] for r in projection['requirements']}
        # Never accept a second competing set of model-authored links.
        for decision in value['requirements']:
            if 'evidence' in decision or 'claim_ids' in decision:
                raise ValueError('redundant_requirement_links_not_allowed')
            if value['answerable'] and decision.get('diagnostic_evidence'):
                raise ValueError('diagnostic_evidence_only_for_abstention')
        for claim in value['claims']:
            if not set(claim['requirement_ids']) <= expected:
                raise ValueError('invalid_claim_requirements')
        for decision in value['requirements']:
            refs, ids = decision.pop('diagnostic_evidence', []), []
            for claim in value['claims']:
                if decision['requirement_id'] in claim['requirement_ids']:
                    ids.append(claim['claim_id'])
                    for ref in claim['evidence']:
                        if ref not in refs:
                            refs.append(ref)
            decision.update(evidence=refs, claim_ids=ids)
            if value['answerable'] is False and not refs and decision.get('epistemic_sufficient') is True:
                # An already-abstained answer cannot publish anything. Missing private
                # diagnostic support is unknown, never promoted to factual support.
                decision.update(epistemic_sufficient=False, status='insufficient',
                    requested_value_supported=None, missing_facets=['relation'],
                    absence_reason='No diagnostic evidence supplied for this requirement')
                transport_normalizations.append('unsupported_private_diagnostic_downgraded')
        result = frozen_validate(json.dumps(value, ensure_ascii=False), full_schema, projection, original, catalog)
        result['transport_normalizations'] = transport_normalizations
        return result
    except (ValueError, KeyError, TypeError) as exc:
        return {'valid': False, 'errors': [str(exc)], 'output': None, 'semantic_support_verified': False}
