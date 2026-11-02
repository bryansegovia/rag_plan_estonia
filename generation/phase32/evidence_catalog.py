"""Literal, request-local paragraph/row locators; original chunks stay intact."""
import hashlib
import re

from generation.table_citations import sources, context


def build(payload):
    originals, blocks = sources()
    units = []
    if len(payload['chunks']) != 5 or len({c['chunk_id'] for c in payload['chunks']}) != 5:
        raise ValueError('expected_five_unique_historical_chunks')
    for sent in payload['chunks']:
        original = originals[sent['chunk_id']]
        if any(original[k] != sent[k] for k in ['text', 'chunk_sha256', 'pages', 'section',
                                                'subsection', 'program', 'relational_eligible']):
            raise ValueError('source_integrity_mismatch')
        if not sent['relational_eligible']:
            raise ValueError('ineligible_chunk')
        text = sent['text']
        spans = []
        # Blank-line paragraphs; table rows use actual newline boundaries. No NLP.
        for match in re.finditer(r'\S(?:.*?\S)?(?=\n\s*\n|\Z)', text, re.S):
            start, end = match.span()
            value = text[start:end]
            if any(line.startswith('|') for line in value.splitlines()):
                cursor = start
                for line in value.splitlines(keepends=True):
                    stripped = line.rstrip('\r\n')
                    if stripped and not re.fullmatch(r'[| :\-]+', stripped):
                        spans.append((cursor, cursor+len(stripped)))
                    cursor += len(line)
            else:
                spans.append((start, end))
        for start, end in spans:
            quote = text[start:end]
            ctx = context(original, quote, blocks)
            if ctx['status'] in ('unavailable', 'ambiguous'):
                continue  # No unverified locator exposed; full chunk remains in payload.
            if quote.startswith('|') and ctx['status'] != 'verified_structure':
                continue  # Header alone is not row evidence.
            key = f"{sent['chunk_id']}:{sent['chunk_sha256']}:{start}:{end}"
            units.append({'evidence_id': 'e-'+hashlib.sha256(key.encode()).hexdigest()[:20],
                'chunk_id': sent['chunk_id'], 'chunk_sha256': sent['chunk_sha256'],
                'start': start, 'end': end, 'text': quote, 'table_context': ctx})
    return {'schema_version': 'phase32.catalog.v1', 'offset_policy': 'Python Unicode codepoints, end exclusive',
            'units': units}


def resolve(reference, payload, catalog):
    units = {u['evidence_id']: u for u in catalog['units']}
    if type(reference) is not dict or set(reference) != {'chunk_id', 'evidence_id'}:
        raise ValueError('invalid_locator_fields')
    unit = units.get(reference['evidence_id'])
    chunks = {c['chunk_id']: c for c in payload['chunks']}
    if not unit or reference['chunk_id'] != unit['chunk_id'] or unit['chunk_id'] not in chunks:
        raise ValueError('locator_not_in_sent_catalog')
    chunk = chunks[unit['chunk_id']]
    if not chunk['relational_eligible'] or chunk['chunk_sha256'] != unit['chunk_sha256']:
        raise ValueError('locator_integrity_mismatch')
    if chunk['text'][unit['start']:unit['end']] != unit['text']:
        raise ValueError('locator_offset_mismatch')
    # Recompute instead of trusting context supplied back by a caller/model.
    originals, blocks = sources()
    original = originals[unit['chunk_id']]
    if chunk['text'] != original['text'] or chunk['chunk_sha256'] != original['chunk_sha256']:
        raise ValueError('locator_source_changed')
    ctx = context(original, unit['text'], blocks)
    if ctx['status'] in ('unavailable', 'ambiguous'):
        raise ValueError('locator_context_unverified')
    return {'chunk_id': unit['chunk_id'], 'evidence_id': unit['evidence_id'],
            'quote': chunk['text'][unit['start']:unit['end']], 'start': unit['start'],
            'end': unit['end'], 'chunk_sha256': unit['chunk_sha256'], 'table_context': ctx}
