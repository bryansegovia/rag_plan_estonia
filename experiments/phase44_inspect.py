"""Offline semantic review view; never used as model input."""
import copy
from experiments.phase44_top10 import BASE, COMPARATOR, ROOT, read, sha
from retrieval.core import write_json, digest


def cases():
    return [read(p) for p in sorted((BASE/'cases').glob('*/result.json'))]


def sync_identical_reviews():
    path=BASE/'manual_review.json'
    manual=read(path) if path.exists() else {'method':'Offline agent review; exact public-output/source equivalence reuses frozen Phase43R review, changed answers reviewed individually.','human_signoff':False,'reviews':[],'failure_reviews':[]}
    existing={r['id'] for r in manual['reviews']}
    old={c['id']:c for c in read(COMPARATOR/'results.json')['cases']}
    reviewed={r['id']:r for r in read(COMPARATOR/'semantic_review.json')['reviews']}
    for c in cases():
        output=c.get('public_output');cid=c['id']
        if cid in existing or not output or not output['answerable'] or not c['B10']:continue
        previous=old[cid]['result']['public_output']
        if output==previous and cid in reviewed:
            review=copy.deepcopy(reviewed[cid]);review['review_origin']='exact frozen Phase43R public output, claim texts, quotes and contexts; same source hashes'
            review['source_review_sha256']=sha(COMPARATOR/'semantic_review.json');review['public_output_sha256']=digest(output)
            manual['reviews'].append(review)
    write_json(path,manual)
    return manual


if __name__=='__main__':
    manual=sync_identical_reviews();reviewed={r['id'] for r in manual['reviews']}
    gold={g['id']:g for g in read(ROOT/'data/reserved_eval_v1/gold.json')['gold']}
    for c in cases():
        output=c.get('public_output');cid=c['id']
        if not output or not output['answerable'] or cid in reviewed:continue
        folder=BASE/'cases'/cid
        print('\nID',cid,'QUESTION',c['question'],'B10',c['B10'])
        print('GOLD',gold[cid]['gold_answer'])
        print('REQUIREMENTS',[(r['requirement_id'],r['request']) for r in read(folder/'requirements_projection.json')['requirements']])
        for claim in output['claims']:
            print('CLAIM',claim['claim_id'],claim['requirement_ids'],claim['text'])
            for citation in claim['citations']:
                print('QUOTE',citation['chunk_id'],citation['start'],citation['end'],citation['quote'])
                print('PARENTS',[(p['role'],p['text']) for p in citation['citation_context'].get('parents',[])])
        for ch in read(folder/'input.json')['chunks']:
            if ch['chunk_id'] in output['evidence']:print('FULL SOURCE',ch['chunk_id'],ch['pages'],ch['text'])
