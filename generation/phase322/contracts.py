"""Strict structured output schemas. Semantic truth is not a schema property."""
DATA_TYPES = ['number', 'location', 'entity', 'date', 'duration', 'boolean', 'list', 'text']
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
    fields['data_type'] = {'type': ['string', 'null'], 'enum': [*DATA_TYPES, None]}
    fields['domain'] = {'type': 'null'}
    fields['conditions'] = {'anyOf': [array(string(), 1), {'type': 'null'}]}
    return obj({'schema_version': string(['phase322.requirements.v1']),
                'requirements': array(obj(fields), 1)})


from generation.phase32.contracts import grounding_schema
