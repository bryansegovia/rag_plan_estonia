"""Frozen pilot: select operating point on development, then evaluate once."""
import argparse
import json
import math
import statistics
import time

import psutil
from .core import ROOT,load_chunks,write_json,digest
from .benchmark import MemorySampler
from .sufficiency import config,verify_freeze,public_question,EvidenceGate,SufficiencyEvaluator,decide


def metrics(rows):
    tp=sum(r['top5_sufficient'] and r['decision']=='attempt_answer' for r in rows)
    fp=sum(not r['top5_sufficient'] and r['decision']=='attempt_answer' for r in rows)
    fn=sum(r['top5_sufficient'] and r['decision']=='abstain' for r in rows)
    tn=sum(not r['top5_sufficient'] and r['decision']=='abstain' for r in rows)
    n=len(rows);accepted=tp+fp
    precision=tp/accepted if accepted else None
    recall=tp/(tp+fn) if tp+fn else None
    neg=fp+tn;rate=fp/neg if neg else None
    # Wilson 95% interval, descriptive only; family-correlated examples violate independence.
    if neg:
        z=1.959963984540054;den=1+z*z/neg
        centre=(rate+z*z/(2*neg))/den
        half=z*math.sqrt(rate*(1-rate)/neg+z*z/(4*neg*neg))/den
        interval=[max(0.,centre-half),min(1.,centre+half)]
    else:interval=None
    return {'count':n,'true_accept':tp,'false_accept':fp,'false_reject':fn,'true_reject':tn,
        'confusion_matrix':{'actual_top5_sufficient':{'attempt_answer':tp,'abstain':fn},
            'actual_top5_insufficient':{'attempt_answer':fp,'abstain':tn}},
        'acceptance_precision':precision,'acceptance_recall':recall,'coverage':accepted/n if n else None,
        'false_accept_rate':rate,'false_reject_rate':fn/(tp+fn) if tp+fn else None,
        'false_accept_rate_wilson95':interval,
        'f0_5':1.25*tp/(1.25*tp+fp+.25*fn) if tp+fp+fn else 0.,
        'corpus_sufficient_count':sum(r['corpus_sufficient'] for r in rows),
        'top5_sufficient_count':sum(r['top5_sufficient'] for r in rows),
        'retrieval_insufficient_count':sum(r['corpus_sufficient'] and not r['top5_sufficient'] for r in rows),
        'accept_without_corpus_evidence':sum(not r['corpus_sufficient'] and r['decision']=='attempt_answer' for r in rows),
        'accept_retrieval_failure':sum(r['corpus_sufficient'] and not r['top5_sufficient'] and r['decision']=='attempt_answer' for r in rows)}


def select_point(rows,candidate):
    if candidate=='controls_only':return {'qa_margin':None,'nli_margin':None,'source':'development_only'}
    qa=sorted({r['features']['qa_margin'] for r in rows if r['features']['qa_margin'] is not None})
    ni=sorted({r['features']['nli_margin'] for r in rows if r['features']['nli_margin'] is not None})
    qa=qa+[max(qa)+1] if qa else [1.]
    ni=ni+[max(ni)+1] if ni else [None]
    best=None
    for q in qa:
        for n in ni:
            point={'qa_margin':q,'nli_margin':n}
            scored=[dict(r,**decide(r['features'],point)) for r in rows]
            m=metrics(scored)
            key=(m['f0_5'],-m['false_accept'],m['acceptance_recall'] or 0.,q,n if n is not None else 0.)
            if best is None or key>best[0]:best=(key,point,m)
    return dict(best[1],source='development_only',development_metrics=best[2],
                objective='Maximum development F0.5, tie-break fewer false_accept, greater recall, conservative margins. Not a final safety threshold.')


def summary(rows):
    m=metrics(rows);times=[t for r in rows for t in r['latency_samples_seconds']]
    m.update({'evaluator_latency_mean_seconds':statistics.mean(times),
        'evaluator_latency_p95_seconds':sorted(times)[math.ceil(.95*len(times))-1],
        'estimated_pipeline_latency_mean_seconds':statistics.mean(r['retrieval_seconds']+statistics.mean(r['latency_samples_seconds']) for r in rows),
        'latency_scope':'Frozen retrieval excluded from evaluator latency; pipeline mean is sum of separately measured retrieval and evaluator times, not a live end-to-end benchmark.',
        'repeat_features_identical':all(r['repeat_features_identical'] for r in rows),
        'by_category':{c:metrics([r for r in rows if r['category']==c]) for c in sorted({r['category'] for r in rows})},
        'errors':[{'id':r['id'],'question':r['question'],'type':'false_accept' if r['decision']=='attempt_answer' else 'false_reject',
            'corpus_sufficient':r['corpus_sufficient'],'top5_sufficient':r['top5_sufficient'],
            'reason_codes':r['reason_codes'],'features':r['features']} for r in rows
            if (r['decision']=='attempt_answer')!=r['top5_sufficient']]})
    return m


def run(candidate):
    verify_freeze();cfg=config()
    dataset=json.loads((ROOT/'data/phase22/pilot.json').read_text(encoding='utf8'))
    snapshots={r['id']:r['retrieval'] for r in map(json.loads,(ROOT/'data/phase22/retrieved_top5.jsonl').read_text(encoding='utf8').splitlines())}
    cs=load_chunks(ROOT/'data/chunks.jsonl')
    if digest(cs)!=dataset['corpus_fingerprint']:raise ValueError('Pilot corpus changed.')
    gate=EvidenceGate(cs,next(iter(snapshots.values()))['coverage'])
    with MemorySampler() as memory:
        start=time.perf_counter();evaluator=SufficiencyEvaluator(cfg,gate,candidate)
        load=time.perf_counter()-start;after=psutil.Process().memory_info().rss
        warm=next(q for q in dataset['questions'] if q['category']=='direct')
        evaluator.features(public_question(warm),snapshots[warm['id']]['results'])
        output={'candidate':candidate,'load_seconds':load,
            'qa_parameters':evaluator.qa.parameter_count if evaluator.qa else 0,
            'nli_parameters':evaluator.nli.parameter_count if evaluator.nli else 0,
            'qa_load_seconds':evaluator.qa.load_seconds if evaluator.qa else 0,
            'nli_load_seconds':evaluator.nli.load_seconds if evaluator.nli else 0,'splits':{}}
        for split in ('development','evaluation'):
            rows=[]
            for q in dataset['questions']:
                if q['split']!=split:continue
                snapshot=snapshots[q['id']];observed=[];times=[]
                for repeat in range(cfg['repetitions']):
                    f=evaluator.features(public_question(q),snapshot['results']);times.append(f['evaluator_seconds'])
                    observed.append({k:v for k,v in f.items() if k!='evaluator_seconds'})
                row={'id':q['id'],'category':q['category'],'question':q['question'],
                    'corpus_sufficient':q['corpus_sufficient'],'top5_sufficient':q['top5_sufficient'],
                    'features':f,'latency_samples_seconds':times,'repeat_features_identical':all(x==observed[0] for x in observed),
                    'retrieval_seconds':snapshot['timing']['total_seconds']}
                rows.append(row)
                print(candidate,split,q['id'],flush=True)
            if split=='development':
                point=select_point(rows,candidate)
                # Seal the point BEFORE accessing evaluation examples or scoring them.
                write_json(ROOT/f'data/phase22/points/{candidate}.json',point)
                output['operating_point']=point
            scored=[dict(r,**decide(r['features'],point)) for r in rows]
            output['splits'][split]={'summary':summary(scored),'results':scored}
        output['memory']={'rss_after_load_mib':after/1024**2,'peak_sampled_rss_mib':max(memory.peak,psutil.Process().memory_info().rss)/1024**2,
            'sampling_interval_ms':25,'scope':'Evaluator process, excludes separate BGE-M3 and Qdrant processes.'}
        output['qa_windows']=evaluator.qa.windows if evaluator.qa else 0
        output['nli_windows']=evaluator.nli.windows if evaluator.nli else 0
        write_json(ROOT/f'data/phase22/{candidate}.json',output)
    print('COMPLETED',candidate,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--candidate',choices=config()['candidates'],required=True)
    run(parser.parse_args().candidate)
