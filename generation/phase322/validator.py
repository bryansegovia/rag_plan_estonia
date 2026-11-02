"""Deterministic structural/provenance validation, not semantic entailment."""
from generation.contracts import parse_wire
from .contracts import FACETS, REQUIREMENT_KEYS, DATA_TYPES
from generation.phase32.validator import grounding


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
        value = load(raw, ['schema_version', 'requirements'], 'phase322.requirements.v1')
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
            if (row['conditions'] is not None and not strings(row['conditions'], True)) or not strings(row['question_segment_ids'], True) or not set(row['question_segment_ids']) <= segments:
                raise ValueError('invalid_question_locators_or_conditions')
            if row['domain'] is not None:
                raise ValueError('domain_must_be_null')
            if row['data_type'] is not None and row['data_type'] not in DATA_TYPES:
                raise ValueError('invalid_data_type_enum')
            # Only explicit constraints are literal; descriptors are not constraints.
            values = [row[k] for k in ['entity', 'relation', 'unit', 'period'] if row[k] is not None] + (row['conditions'] or [])
            referenced_texts = [s['text'] for s in question_payload['question_segments'] if s['segment_id'] in row['question_segment_ids']]
            if any(not any(value in text for text in referenced_texts) for value in values):
                raise ValueError('attribute_not_literal_in_question')
            ids.append(row['requirement_id']); used.update(row['question_segment_ids'])
        if len(ids) != len(set(ids)) or used != segments:
            raise ValueError('duplicate_requirements_or_uncovered_question_segments')
        return {'valid': True, 'errors': [], 'output': value, 'semantic_completeness_verified': False}
    except (ValueError, KeyError, TypeError) as exc:
        return failed([str(exc)])

