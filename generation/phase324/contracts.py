"""Epistemic sufficiency is distinct from the polarity of a queried premise."""
from generation.phase323.contracts import requirements_schema
from generation.phase32.contracts import obj, string, array, FACETS


def grounding_schema(requirement_ids, chunk_ids, evidence_ids):
    ref = obj({'chunk_id': string(chunk_ids), 'evidence_id': string(evidence_ids)})
    decision = obj({
        'requirement_id': string(requirement_ids),
        'status': string(['supported', 'contradicted', 'insufficient', 'ambiguous']),
        'epistemic_sufficient': {'type': 'boolean'},
        'proposition_polarity': string(['confirmed', 'refuted', 'not_applicable', 'unknown']),
        'requested_value_supported': {'type': ['boolean', 'null']},
        'absence_reason': string(nullable=True),
        'evidence': array(ref), 'missing_facets': array(string(FACETS)),
        'claim_ids': array(string())})
    binding = obj({'source_evidence_id': string(evidence_ids), 'source_text': string(),
                   'value': string(), 'measure': string(nullable=True),
                   'period': string(nullable=True), 'referent': string(nullable=True),
                   'unit': string(nullable=True)})
    claim = obj({'claim_id': string(), 'requirement_ids': array(string(requirement_ids), 1),
                 'text': string(), 'evidence': array(ref, 1),
                 'evidence_bundle_complete': {'type': 'boolean'},
                 'numeric_bindings': array(binding)})
    return obj({'schema_version': string(['phase324.grounding.v1']),
                'answerable': {'type': 'boolean'}, 'requirements': array(decision, 1),
                'claims': array(claim)})
