"""Literal preceding catalog span, provenance only; no semantic inference."""
from copy import deepcopy
from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context

def attach(output,payload,catalog):
    output=deepcopy(output)
    if not output or not output['answerable']:return output
    chunks={c['chunk_id']:c for c in payload['chunks']}
    units=catalog['units']
    for claim in output['claims']:
        for citation in claim['citations']:
            if citation['table_context']['status']!='not_applicable':continue
            previous=[u for u in units if u['chunk_id']==citation['chunk_id'] and u['end']<=citation['start'] and u.get('table_context',{}).get('status')=='not_applicable']
            if not previous:continue
            unit=max(previous,key=lambda u:u['end'])
            gap=chunks[citation['chunk_id']]['text'][unit['end']:citation['start']]
            if gap.strip():continue
            ref={k:unit[k] for k in ['chunk_id','evidence_id']}
            adjacent=resolve(ref,payload,catalog)
            adjacent['citation_context']=context(adjacent)
            citation['adjacent_context']={'role':'immediately_preceding_source_span','semantic_support_verified':False,'rule':'same_chunk_existing_locator_separated_only_by_whitespace','source':adjacent}
    return output
