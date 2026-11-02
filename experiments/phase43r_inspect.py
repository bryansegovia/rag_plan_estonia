"""Offline review view; never used as generation input."""
from experiments.phase43r_technical import BASE, ORIGINAL, ROOT, read


def current_cases():
    progress=read(BASE/'progress.json') if (BASE/'progress.json').exists() else {}
    result=[]
    for c in read(BASE/'cases.json')['cases']:
        p=ROOT/progress[c['id']] if c['id'] in progress else BASE/'cases'/c['id']/'result.json'
        if p.exists():result.append(read(p))
    return result


if __name__=='__main__':
    reviewed={r['id'] for r in read(BASE/'manual_review.json')['reviews']}
    gold={g['id']:g for g in read(ROOT/'data/reserved_eval_v1/gold.json')['gold']}
    for c in current_cases():
        public=c.get('public_output')
        if not public or not public['answerable'] or c['id'] in reviewed:continue
        cid=c['id'];source=ORIGINAL/'cases'/cid
        print('\nID',cid,'Q',c['question'],'B20',c['B20'])
        print('GOLD',gold[cid]['gold_answer'])
        print('REQUIREMENTS',[(r['requirement_id'],r['request']) for r in read(source/'requirements_projection.json')['requirements']])
        for claim in public['claims']:
            print('CLAIM',claim['claim_id'],claim['requirement_ids'],claim['text'])
            for citation in claim['citations']:
                print('QUOTE',citation['chunk_id'],citation['start'],citation['end'],citation['quote'])
                print('PARENTS',[(p['role'],p['text']) for p in citation['citation_context'].get('parents',[])])
        for ch in read(source/'input.json')['chunks']:
            if ch['chunk_id'] in public['evidence']:print('FULL SOURCE',ch['chunk_id'],ch['pages'],ch['text'])
