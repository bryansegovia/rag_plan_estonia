"""Expose the verified header when presenting a full source table row."""
from copy import deepcopy

def attach_headers(output):
    output=deepcopy(output)
    if not output or not output['answerable']:return output
    for claim in output['claims']:
        for citation in claim['citations']:
            ctx=citation['table_context']
            if ctx['status']!='verified_structure':continue
            rows=ctx.get('rows',[])
            if any(claim['text']==row['text'] for row in rows) and ctx.get('header') and ctx.get('separator'):
                claim['text']=ctx['header']['text']+'\n'+ctx['separator']['text']+'\n'+claim['text']
                claim['presentation']={'kind':'verified_table_header_and_literal_row','source_block_id':ctx['source_block_id'],'source_row_text_unchanged':True}
                break
    output['answer']='\n'.join(c['text'] for c in output['claims'])
    return output
