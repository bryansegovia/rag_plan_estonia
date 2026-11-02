"""Presentation-only structural ancestry, using the frozen extraction state machine.

No question input, semantic inference, fuzzy matching or modification of evidence.
Level 1 resets section; every other heading replaces subsection, exactly as in
scripts/chunking.py. A preceding same-level heading is never assumed a parent.
"""
import hashlib
import json
from functools import lru_cache

from retrieval.core import ROOT
from generation.table_citations import sources, occurrences


@lru_cache(maxsize=1)
def structure():
    pages = [json.loads(line) for line in (ROOT/'data/pages.jsonl').read_text(encoding='utf8').splitlines()]
    states = {}
    section = subsection = None
    for page in pages:
        for block in page['blocks']:
            if block['content_type'] == 'heading':
                if block.get('heading_level') == 1:
                    section, subsection = block, None
                else:
                    subsection = block
            states[block['id']] = (section, subsection)
    return states


def context(citation):
    unavailable = {'status': 'unavailable', 'parents': [], 'pages': [],
                   'reason': 'no_unique_verified_structural_parent'}
    if citation['table_context']['status'] == 'verified_structure':
        return {'status': 'not_applicable', 'reason': 'table_context_preserved', 'parents': [], 'pages': []}
    originals, blocks = sources()
    original = originals[citation['chunk_id']]
    start, end = citation['start'], citation['end']
    if original['text'][start:end] != citation['quote'] or original['chunk_sha256'] != citation['chunk_sha256']:
        raise ValueError('narrative_context_source_mismatch')
    covered, parents, origins = set(), {}, []
    for span in original['source_spans']:
        if 'char_start' not in span or 'char_end' not in span:
            continue
        block = blocks[span['block_id']]
        piece = block['text'][span['char_start']:span['char_end']]
        positions = occurrences(original['text'], piece) if piece else []
        if len(positions) != 1:
            continue
        lo, hi = max(start, positions[0]), min(end, positions[0]+len(piece))
        if lo >= hi:
            continue
        if block['content_type'] == 'table':
            return unavailable
        active = structure().get(block['id'])
        if not active:
            return unavailable
        if tuple(h['text'] if h else None for h in active) != (original['section'], original['subsection']):
            return unavailable
        covered.update(range(lo, hi))
        origins.append({'block_id': block['id'], 'page': block['page'],
                        'start': span['char_start']+lo-positions[0],
                        'end': span['char_start']+hi-positions[0]})
        for role, heading in zip(('section', 'subsection'), active):
            if heading and heading['id'] != block['id']:
                parents[(role, heading['id'])] = heading
    if any(not original['text'][i].isspace() and i not in covered for i in range(start, end)) or not parents:
        return unavailable
    rows = []
    for (role, block_id), heading in parents.items():
        rows.append({'role': role, 'text': heading['text'], 'block_id': block_id,
                     'page': heading['page'], 'start': 0, 'end': len(heading['text']),
                     'bbox': heading.get('bbox'), 'document_sha256': original['document_sha256'],
                     'block_text_sha256': hashlib.sha256(heading['text'].encode('utf8')).hexdigest(),
                     'relation': 'active_extraction_heading',
                     'inside_cited_chunk': block_id in original['source_block_ids']})
    return {'status': 'verified_structure', 'parents': rows,
            'pages': sorted({row['page'] for row in rows}), 'quote_source_spans': origins,
            'rule': 'frozen_chunking_section_subsection_state',
            'purpose': 'presentation_provenance_only_not_additional_claim_evidence'}
