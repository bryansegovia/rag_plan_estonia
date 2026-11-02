"""Strict structured output schemas. Semantic truth is not a schema property."""
FACETS = ['entity', 'domain', 'relation', 'data_type', 'unit', 'period', 'conditions']
REQUIREMENT_KEYS = {'requirement_id', 'question_segment_ids', 'request', *FACETS}


def obj(properties):
    return {'type': 'object', 'additionalProperties': False,
            'required': list(properties), 'properties': properties}


def string(enum=None, nullable=False):
    result = {'type': ['string', 'null'] if nullable else 'string'}
    if enum is not None:
        result['enum'] = list(enum)
    return result


def array(item, minimum=0):
    return {'type': 'array', 'items': item, 'minItems': minimum}


def requirements_schema(segment_ids):
    fields = {'requirement_id': string(), 'question_segment_ids': array(string(segment_ids), 1),
              'request': string()}
    fields.update({k: string(nullable=True) for k in FACETS if k != 'conditions'})
    fields['conditions'] = {'anyOf': [array(string(), 1), {'type': 'null'}]}
    return obj({'schema_version': string(['phase321.requirements.v1']),
                'requirements': array(obj(fields), 1)})


def grounding_schema(requirement_ids, chunk_ids, evidence_ids):
    evidence = obj({'chunk_id': string(chunk_ids), 'evidence_id': string(evidence_ids)})
    requirement = obj({'requirement_id': string(requirement_ids),
        'status': string(['supported', 'insufficient', 'ambiguous', 'contradicted']),
        'evidence': array(evidence), 'missing_facets': array(string(FACETS)),
        'claim_ids': array(string())})
    claim = obj({'claim_id': string(), 'requirement_ids': array(string(requirement_ids), 1),
                 'text': string(), 'evidence': array(evidence, 1)})
    return obj({'schema_version': string(['phase32.grounding.v1']), 'answerable': {'type': 'boolean'},
                'requirements': array(requirement, 1), 'claims': array(claim)})
