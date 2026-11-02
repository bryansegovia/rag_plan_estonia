"""Reserved v2: one-shot frozen Dense Top20 retrieval. No generation imports.

Gold is not read by this runner. All integrity checks precede query embedding.
"""
import hashlib
import json
from pathlib import Path
import time
from datetime import datetime, timezone
import statistics

from qdrant_client import QdrantClient
from retrieval.core import digest
from retrieval.embeddings import LocalEmbedder
from retrieval.store import QdrantStore
from retrieval.search import SearchEngine

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'data/reserved_eval_v2'

def read(p): return json.loads(p.read_text(encoding='utf-8'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v): p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def verify(files):
    bad=[p for p,h in files.items() if not (ROOT/p).is_file() or sha(ROOT/p)!=h]
    if bad: raise RuntimeError('Protected integrity failure: '+repr(bad))

def snapshot(client,cfg):
    points=[]; offset=None; calls=0
    while True:
        rows,offset=client.scroll(cfg['collection'],limit=256,offset=offset,with_payload=True,with_vectors=True)
        calls+=1
        points.extend(dict(id=str(p.id),payload=p.payload,vector=p.vector) for p in rows)
        if offset is None: break
    points.sort(key=lambda p:p['id'])
    config=client.get_collection(cfg['collection']).config.model_dump(mode='json')
    return dict(count=len(points),vectors_and_payload_sha256=digest(points),collection_config=config), calls+1

def stats(values):
    x=sorted(values)
    # Nearest-rank p95, same explicit definition in report.
    import math
    return dict(mean=statistics.mean(x),p50=statistics.median(x),p95=x[math.ceil(.95*len(x))-1],max=max(x))

class CountStore(QdrantStore):
    query_calls=0
    def query(self,*args,**kwargs):
        self.query_calls+=1
        return super().query(*args,**kwargs)

class CountEmbedder(LocalEmbedder):
    query_embeddings=0
    def encode(self,texts):
        self.query_embeddings+=len(texts)
        return super().encode(texts)

def main():
    if (BASE/'retrieval_top20.json').exists() or (BASE/'freeze2_execution_started.json').exists():
        raise RuntimeError('One-shot run already started; no automatic repeat.')
    m=read(BASE/'dataset_manifest.json')
    verify(m['files']);verify(m['protected_source_sha256'])
    assert sha(ROOT/'RESERVED_EVAL_V2.md')==m['documentation_sha256']
    verify(read(BASE/'historical_snapshot.json'))
    candidate=read(BASE/'candidate_pipeline_manifest.json');verify(candidate['source_sha256'])
    questions=read(BASE/'questions.json')['questions'];a=read(BASE/'a_labels.json')
    assert len(questions)==50 and sum(a.values())==33 and len(a)==50
    cfg=read(ROOT/'config/retrieval.json')
    client=QdrantClient(url=cfg['url'],timeout=120)
    try:
        before,admin=snapshot(client,cfg)
        expected=read(ROOT/'data/phase44_top10_comparison/manifest.json')['index_after']
        if before!=expected: raise RuntimeError('Qdrant snapshot differs; no retrieval authorized.')
        save(BASE/'freeze2_index_before.json',before)
        embedder=CountEmbedder(cfg);store=CountStore(cfg,client=client)
        engine=SearchEngine(cfg,store,embedder)
        admin+=2 # SearchEngine.records(): 381 payloads in two scroll requests.
        embedder.load()
        save(BASE/'freeze2_preflight.json',dict(timestamp_utc=datetime.now(timezone.utc).isoformat(),
            freeze1_manifest_sha256=sha(BASE/'dataset_manifest.json'),checks_passed=True,
            questions=50,A_true=33,A_false=17,index_matches_expected=True,
            config_sha256=sha(ROOT/'config/retrieval.json'),embedding_load_seconds=embedder.load_seconds,
            index_snapshot=before,query_embeddings_before_start=embedder.query_embeddings))
        save(BASE/'freeze2_execution_started.json',dict(timestamp_utc=datetime.now(timezone.utc).isoformat(),
            one_shot=True,query_count=50,quality_retries=False,model_calls_authorized=False))
        journal=BASE/'freeze2_retrieval_journal.jsonl'
        rows=[]
        with journal.open('x',encoding='utf-8') as stream:
            for q in questions:
                out=engine.search(q['question'],top_k=20)
                results=[]
                for h in out['results']:
                    c=h['chunk']
                    assert c['relational_eligible'] is True
                    results.append(dict(rank=h['rank'],chunk_id=c['id'],score=h['score'],
                        text=c['text'],text_sha256=hashlib.sha256(c['text'].encode()).hexdigest(),
                        physical_pages=c['pages'],relational_eligible=c['relational_eligible'],
                        metadata=c))
                assert len(results)==20 and len({r['chunk_id'] for r in results})==20
                row=dict(question_id=q['id'],category=q['category'],question=q['question'],
                         timing=out['timing'],results=results)
                stream.write(json.dumps(row,ensure_ascii=False)+'\n');stream.flush()
                rows.append(row)
                print(f"{len(rows)}/50 {q['id']} {out['timing']['total_seconds']:.3f}s",flush=True)
        assert embedder.query_embeddings==50 and store.query_calls==50
        result=dict(schema_version='reserved_v2.top20.v1',dataset_role='INDEPENDENT_BENCHMARK',
            production_approved=False,generation_executed=False,query_embeddings=50,retrieval_calls=50,
            qdrant_query_calls=50,stage1_calls=0,stage2_calls=0,Gemini_calls=0,generation_calls=0,
            retrieval_config_sha256=sha(ROOT/'config/retrieval.json'),cases=rows,
            latency_seconds={key:stats([r['timing'][key] for r in rows]) for key in
                ['embedding_seconds','qdrant_seconds','total_seconds']},
            latency_method='p50 median; p95 nearest rank; model preload excluded and recorded separately.')
        save(BASE/'retrieval_top20.json',result)
        # Freeze immediately, before reading any gold requirements or adjudication.
        save(BASE/'freeze2_top20_manifest.json',dict(frozen_at_utc=datetime.now(timezone.utc).isoformat(),
            files={p.relative_to(ROOT).as_posix():sha(p) for p in [BASE/'retrieval_top20.json',journal]},
            retrieval_calls=50,query_embeddings=50,adjudication_started=False,generation_calls=0))
        after,extra=snapshot(client,cfg);admin+=extra
        save(BASE/'freeze2_index_after.json',after)
        assert after==before
        verify(m['files']);verify(m['protected_source_sha256']);verify(candidate['source_sha256'])
        save(BASE/'freeze2_retrieval_integrity.json',dict(protected_changes=[],index_unchanged=True,
            qdrant_search_calls=50,qdrant_administrative_read_calls=admin,
            qdrant_write_calls=0,query_embeddings=50,model_loads=1,generation_calls=0,
            new_retrieval_runner_sha256=sha(Path(__file__))))
        print('TOP20 FROZEN; STOP before adjudication',flush=True)
    finally: client.close()

if __name__=='__main__': main()
