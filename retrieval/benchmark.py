"""Real experiments in fresh processes; report scores and resources separately."""
import argparse
import hashlib
import json
import math
import statistics
import threading
import time
import psutil
from .core import ROOT,digest,load_config,write_json
from .optimized import OptimizedEngine,optimization_config
from .search import SearchEngine
from .store import QdrantStore
from .embeddings import LocalEmbedder


class MemorySampler:
    def __init__(self):
        self.stop=threading.Event();self.peak=0;self.process=psutil.Process()
    def sample(self):
        while not self.stop.is_set():
            self.peak=max(self.peak,self.process.memory_info().rss)
            self.stop.wait(.025)
    def __enter__(self):
        self.before=self.process.memory_info().rss
        self.thread=threading.Thread(target=self.sample,daemon=True);self.thread.start();return self
    def __exit__(self,*args):
        self.peak=max(self.peak,self.process.memory_info().rss);self.stop.set();self.thread.join()


def metrics(gold,ids):
    gold=set(gold)
    ranks=[i+1 for i,x in enumerate(ids[:5]) if x in gold]
    return {'recall_at_5':len(gold.intersection(ids[:5]))/len(gold),
        'recall_at_10':len(gold.intersection(ids[:10]))/len(gold),
        'mrr_at_5':1/min(ranks) if ranks else 0.,'hit_at_5':float(bool(ranks)),
        'all_evidence_at_5':float(gold.issubset(ids[:5]))}


def validate(dataset,base):
    if dataset['corpus_fingerprint']!=digest(base.chunks) or dataset['document_sha256']!=base.document_sha:
        raise ValueError('Dataset desactualizado.')
    chunks={c['id']:c for c in base.chunks}
    for q in dataset['questions']:
        for e in q['evidence']:
            c=chunks[e['chunk_id']]
            if c['chunk_sha256']!=e['chunk_sha256'] or e['quote'] not in c['text'] or not set(e['pages']).issubset(c['pages']) or not c['relational_eligible']:
                raise ValueError(f"Gold inválido: {q['id']}")


def run(strategy,output):
    config=optimization_config();bc=load_config(config['baseline_config'])
    protocol=json.loads((ROOT/'data/phase21/frozen_protocol.json').read_text(encoding='utf8'))
    for key,path in [('development_sha256','data/phase2/evaluation.json'),
                     ('independent_sha256','data/phase21/independent.json'),
                     ('optimization_config_sha256','config/optimization.json')]:
        if hashlib.sha256((ROOT/path).read_bytes()).hexdigest()!=protocol[key]:
            raise ValueError(f'Entrada congelada modificada: {path}')
    with MemorySampler() as memory:
        start=time.perf_counter()
        base=SearchEngine(bc,QdrantStore(bc),LocalEmbedder(bc))
        engine=OptimizedEngine(base,config,strategy)
        base.embedder.load()
        if engine.reranker:engine.reranker.load()
        load=time.perf_counter()-start
        after_load=psutil.Process().memory_info().rss
        engine.search('¿Cuál es la misión del plan?',top_k=5)
        output_data={'strategy':strategy,'config':config,'embedding_fingerprint':base.signature,
            'load_seconds':load,'embedding_load_seconds':base.embedder.load_seconds,
            'reranker_load_seconds':engine.reranker.load_seconds if engine.reranker else 0,'splits':{}}
        for split,path in [('development','data/phase2/evaluation.json'),('independent','data/phase21/independent.json')]:
            dataset=json.loads((ROOT/path).read_text(encoding='utf8'));validate(dataset,base)
            rows=[];times=[];repeat_same=True
            for q in dataset['questions']:
                filters=q.get('filters',{}).copy()
                filters.setdefault('relational',q.get('relational',False))
                observed=[];response=None
                for repeat in range(config['repetitions']):
                    response=engine.search(q['question'],top_k=5,**filters)
                    times.append(response['timing']['total_seconds'])
                    observed.append([h['chunk']['id'] for h in response['results']])
                repeat_same &= all(ids==observed[0] for ids in observed)
                ranking=engine.last_ranking[:10]
                if strategy=='dense':
                    # Supplementary top10 fetch is outside top5 production latency.
                    ranking=base.search(q['question'],10,filters.get('page'),filters.get('program'),filters.get('relational',False))['results']
                row={'id':q['id'],'question':q['question'],'category':q['category'],
                     'gold':[e['chunk_id'] for e in q['evidence']],
                     'retrieved':[{'id':h['chunk']['id'],'pages':h['chunk']['pages'],'score':h['score']} for h in ranking],
                     'diagnostic':response['diagnostic'],'latency_seconds':response['timing']['total_seconds']}
                if q['evidence']:
                    row.update(metrics(row['gold'],[h['chunk']['id'] for h in ranking]))
                rows.append(row)
                print(strategy,split,q['id'],flush=True)
            answerable=[r for r in rows if r['gold']]
            negatives=[r for r in rows if not r['gold']]
            summary={k:statistics.mean(r[k] for r in answerable) for k in ('recall_at_5','recall_at_10','mrr_at_5','hit_at_5','all_evidence_at_5')}
            summary.update({'answerable_count':len(answerable),'negative_count':len(negatives),
                'latency_mean_seconds':statistics.mean(times),'latency_p95_seconds':sorted(times)[math.ceil(.95*len(times))-1],
                'repeated_rankings_identical':bool(repeat_same),
                'negative_diagnostics':{c:{'count':sum(r['category']==c for r in negatives),
                    'insufficient':sum(r['category']==c and r['diagnostic']['status']=='insufficient' for r in negatives),
                    'unverified':sum(r['category']==c and r['diagnostic']['status']=='unverified' for r in negatives)} for c in sorted({r['category'] for r in negatives})},
                'confirmed_sufficient_outputs':sum(r['diagnostic']['status']=='sufficient' for r in rows)})
            output_data['splits'][split]={'dataset_sha256_canonical':digest(dataset),'summary':summary,'results':rows}
        output_data['memory']={'rss_before_load_mib':memory.before/1024**2,'rss_after_load_mib':after_load/1024**2,
            'peak_sampled_rss_mib':max(memory.peak,psutil.Process().memory_info().rss)/1024**2,
            'sampling_interval_ms':25,'scope':'Proceso Python completo; RSS incluye páginas compartidas. Muestreo, no pico garantizado ni RAM total del sistema.'}
        output_data['windows_scored']=engine.reranker.windows_scored if engine.reranker else 0
        write_json(ROOT/output,output_data)
    print(json.dumps({k:v for k,v in output_data.items() if k not in ('splits','config')},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--strategy',required=True,choices=optimization_config()['strategies']);parser.add_argument('--output',required=True)
    args=parser.parse_args();run(args.strategy,args.output)
