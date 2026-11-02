"""Read-only table citation context. Never interprets the question or changes quotes."""
import copy
import json
from functools import lru_cache

from retrieval.core import ROOT
from .contracts import validate_wire


@lru_cache(maxsize=1)
def sources():
    chunks = {c['id']: c for c in map(json.loads, (ROOT / 'data/chunks.jsonl').read_text(encoding='utf-8').splitlines())}
    blocks = {b['id']: b for p in map(json.loads, (ROOT / 'data/pages.jsonl').read_text(encoding='utf-8').splitlines()) for b in p['blocks']}
    return chunks, blocks


def occurrences(text, fragment):
    positions, start = [], 0
    while (start := text.find(fragment, start)) >= 0:
        positions.append(start)
        start += 1
    return positions


def span(text, fragment):
    positions = occurrences(text, fragment)
    if len(positions) != 1:
        return None
    return {'text': fragment, 'start': positions[0], 'end': positions[0] + len(fragment)}


def context(chunk, quote, blocks):
    if not chunk['relational_eligible']:
        return {'status': 'unavailable', 'reason': 'ineligible'}
    text = chunk['text']
    quote_positions = occurrences(text, quote)
    if len(quote_positions) != 1:
        return {'status': 'ambiguous', 'reason': 'quote_not_unique'}
    qstart, qend = quote_positions[0], quote_positions[0] + len(quote)
    candidates = []
    for block_id in chunk['source_block_ids']:
        block = blocks[block_id]
        if block['content_type'] != 'table' or not block.get('table'):
            continue
        lines = block['text'].splitlines()
        if len(lines) < 3 or len(lines) - 2 != len(block['table']['rows']):
            continue
        header, separator = span(text, lines[0]), span(text, lines[1])
        rows = []
        for index, line in enumerate(lines[2:]):
            loc = span(text, line)
            if loc and max(loc['start'], qstart) < min(loc['end'], qend):
                rows.append(dict(loc, source_row_index=index))
        if rows:
            candidates.append((block_id, block, header, separator, rows))
    if not candidates:
        # A quote touching a rendered row that cannot be linked to a source table is withheld.
        touched = [line for line in text.splitlines() if line.startswith('|') and quote in line]
        return {'status': 'unavailable' if touched else 'not_applicable', 'reason': 'no_unique_source_row' if touched else 'narrative_quote'}
    if len(candidates) != 1:
        return {'status': 'ambiguous', 'reason': 'multiple_tables'}
    block_id, block, header, separator, rows = candidates[0]
    allowed = {i for s in chunk['source_spans'] if s['block_id'] == block_id for i in s.get('row_indices', [])}
    width = len(block['table']['header'])
    if not header or not separator or any(r['source_row_index'] not in allowed or len(block['table']['rows'][r['source_row_index']]) != width for r in rows):
        return {'status': 'unavailable', 'reason': 'missing_header_or_unverified_row_structure'}
    return {'status': 'verified_structure', 'source_block_id': block_id,
            'header': header, 'separator': separator, 'rows': rows,
            'pages': chunk['pages'], 'semantic_entailment_verified': False}


def validate_with_context(raw_text, payload):
    validation = validate_wire(raw_text, payload)
    if not validation['valid']:
        return validation
    validation = copy.deepcopy(validation)
    original, blocks = sources()
    sent = {c['chunk_id']: c for c in payload['chunks']}
    errors = []
    for claim in validation['output']['claims']:
        for citation in claim['citations']:
            chunk = original[citation['chunk_id']]
            if chunk['chunk_sha256'] != sent[chunk['id']]['chunk_sha256'] or chunk['text'] != sent[chunk['id']]['text']:
                errors.append('table_source_integrity_mismatch')
                continue
            ctx = context(chunk, citation['quote'], blocks)
            citation['table_context'] = ctx
            if ctx['status'] in ('ambiguous', 'unavailable'):
                errors.append('citation_context_' + ctx['status'])
    if errors:
        validation.update(valid=False, errors=sorted(set(errors)), output=None)
    return validation
