"""Controlled source-only expansion and non-fused candidate union."""

def expanded_query(question, requirements):
    if type(question) is not str or not question.strip():raise ValueError('invalid_question')
    if type(requirements) is not list or not requirements:raise ValueError('invalid_requirements')
    parts=[{'source':'original_question','text':question}]
    seen={' '.join(question.split())}
    for i,row in enumerate(requirements):
        if type(row) is not dict:raise ValueError('invalid_requirement')
        for field in ['request','entity','relation']:
            value=row.get(field)
            if field=='request' and (type(value) is not str or not value.strip()):raise ValueError('invalid_request')
            if value is None:continue
            if type(value) is not str or not value.strip():raise ValueError('invalid_optional_field')
            text=' '.join(value.split())
            if text not in seen:
                parts.append({'source':f'requirements[{i}].{field}','text':text});seen.add(text)
    return '\n'.join(p['text'] for p in parts),parts


def union_candidates(original, expanded):
    original_by={c['chunk_id']:c for c in original};expanded_by={c['chunk_id']:c for c in expanded}
    if len(original_by)!=len(original) or len(expanded_by)!=len(expanded):raise ValueError('duplicate_ranking_id')
    ids=list(original_by)+[c['chunk_id'] for c in expanded if c['chunk_id'] not in original_by]
    pool=[]
    for i,cid in enumerate(ids):
        a=original_by.get(cid);b=expanded_by.get(cid)
        if a and b and a['text_sha256']!=b['text_sha256']:raise ValueError('inconsistent_candidate_text')
        chunk=a or b
        pool.append({k:v for k,v in chunk.items() if k not in ['rank','score']} | {
            'pool_position':i+1,'rank_original':a['rank'] if a else None,'score_original':a['score'] if a else None,
            'rank_expanded':b['rank'] if b else None,'score_expanded':b['score'] if b else None,
            'origin':'both' if a and b else 'original' if a else 'expanded'})
    return pool
