"""No model-authored answer field or factual connective prose."""
from .evidence_catalog import resolve

ABSTENTION = 'No encontré evidencia suficiente en los fragmentos recuperados para responder completamente esta pregunta.'


def render(validation, payload, catalog):
    if not validation['valid']:
        return None
    value = validation['output']
    if not value['answerable']:
        return {'answerable': False, 'answer': None, 'claims': [], 'evidence': [], 'pages': []}
    claims, used = [], []
    for claim in value['claims']:
        citations = [resolve(ref, payload, catalog) for ref in claim['evidence']]
        for citation in citations:
            if citation['chunk_id'] not in used: used.append(citation['chunk_id'])
        claims.append({'claim_id': claim['claim_id'], 'requirement_ids': claim['requirement_ids'],
                       'text': claim['text'], 'citations': citations})
    return {'answerable': True, 'answer': '\n'.join(c['text'] for c in claims),
            'claims': claims, 'evidence': used,
            'pages': sorted({p for c in payload['chunks'] if c['chunk_id'] in used for p in c['pages']})}
