"""Optional strategies; the original retrieval CLI remains the dense baseline."""
import argparse
import json
import time
import sys
from .core import ROOT,load_config,write_json
from .embeddings import LocalEmbedder
from .search import SearchEngine
from .store import QdrantStore
from .lexical import BM25,rrf
from .reranking import LocalReranker,download
from .diagnostics import diagnose


def optimization_config():
    return json.loads((ROOT/'config/optimization.json').read_text(encoding='utf8'))


class OptimizedEngine:
    def __init__(self,baseline,config,strategy,reranker=None):
        if strategy not in config['strategies']:
            raise ValueError('Estrategia desconocida.')
        self.base,self.config,self.strategy=baseline,config,strategy
        self.lexical=BM25([c for c in baseline.chunks if c['relational_eligible']],config['bm25_k1'],config['bm25_b'])
        self.reranker=reranker or (LocalReranker(config) if strategy.endswith('_rerank') else None)

    def search(self,question,top_k=5,page=None,program=None,relational=False,evidence_kind='text',required_terms=()):
        if not 1<=top_k<=20:
            raise ValueError('Las estrategias comparadas admiten top-k de 1 a 20.')
        start=time.perf_counter()
        size=top_k if self.strategy=='dense' else self.config['candidate_count']
        dense=self.base.search(question,size,page,program,relational)
        hits=dense['results']
        if self.strategy.startswith('hybrid'):
            lexical=self.lexical.search(question,self.config['candidate_count'],page,program)
            hits=rrf({'dense':hits,'bm25':lexical},self.config['rrf_k'])
        if self.reranker:
            hits=self.reranker.rerank(question,hits[:self.config['candidate_count']])
        self.last_ranking=hits
        selected=[dict(h,rank=i+1) for i,h in enumerate(hits[:top_k])]
        diagnostic=diagnose(question,selected,self.base.coverage,page,evidence_kind,required_terms)
        return dict(dense,results=selected,top_k=top_k,strategy=self.strategy,
            score_type='reranker_logit' if self.reranker else ('rrf' if self.strategy=='hybrid' else 'cosine'),
            diagnostic=diagnostic,timing={'total_seconds':time.perf_counter()-start,'dense_seconds':dense['timing']['total_seconds']})


def main():
    parser=argparse.ArgumentParser(description='Fase 2.1: búsqueda y diagnósticos, sin generación')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('download-reranker')
    search=sub.add_parser('search')
    search.add_argument('question')
    search.add_argument('--strategy',choices=optimization_config()['strategies'])
    search.add_argument('--top-k',type=int,default=5)
    search.add_argument('--page',type=int)
    search.add_argument('--program')
    search.add_argument('--relational',action='store_true')
    search.add_argument('--evidence-kind',choices=['text','visual'],default='text')
    search.add_argument('--require-term',action='append',default=[])
    search.add_argument('--output')
    args=parser.parse_args()
    config=optimization_config()
    if args.command=='download-reranker':
        print(download(config));return
    strategy=args.strategy
    if strategy is None:
        path=ROOT/'config/optimization_selected.json'
        strategy=json.loads(path.read_text(encoding='utf8'))['strategy'] if path.exists() else 'dense'
    base_config=load_config(config['baseline_config'])
    base=SearchEngine(base_config,QdrantStore(base_config),LocalEmbedder(base_config))
    result=OptimizedEngine(base,config,strategy).search(args.question,args.top_k,args.page,args.program,args.relational,args.evidence_kind,args.require_term)
    if args.output:
        write_json(ROOT/args.output,result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf8')
    main()
