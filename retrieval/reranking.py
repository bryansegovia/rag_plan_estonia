"""Local classification-only reranker with full passage window coverage."""
import time
from pathlib import Path
from .core import ROOT, write_json


def download(config):
    import requests
    import hashlib
    from huggingface_hub import snapshot_download
    model,revision=config['reranker_model'],config['reranker_revision']
    folder=Path(snapshot_download(model,revision=revision,cache_dir=str(ROOT/'tmp/models'),
        allow_patterns=['config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','sentencepiece.bpe.model']))
    target=folder/'model.safetensors'
    url=f'https://huggingface.co/{model}/resolve/{revision}/model.safetensors?nocache={time.time_ns()}'
    head=requests.head(url,allow_redirects=False,timeout=30)
    head.raise_for_status()
    expected=head.headers['X-Linked-Etag'].strip('"')
    if not target.exists():
        with requests.get(url,stream=True,timeout=(30,60)) as response:
            response.raise_for_status()
            temp=target.with_suffix('.partial')
            with temp.open('wb') as stream:
                for block in response.iter_content(1024*1024):
                    stream.write(block)
            with temp.open('rb') as stream:
                actual=hashlib.file_digest(stream,'sha256').hexdigest()
            if actual!=expected:
                raise ValueError('Hash de pesos reranker incorrecto.')
            temp.replace(target)
    with target.open('rb') as stream:
        actual=hashlib.file_digest(stream,'sha256').hexdigest()
    if actual!=expected:
        raise ValueError('Hash del reranker local incorrecto.')
    write_json(ROOT/'data/phase21/reranker_manifest.json',{'model':model,'revision':revision,
        'weight_sha256':actual,'weight_bytes':target.stat().st_size,
        'files':[{'name':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(folder.glob('*')) if p.suffix in ('.json','.model')]})
    return folder


class LocalReranker:
    def __init__(self,config):
        self.config=config
        self.model=None
        self.load_seconds=0.
        self.windows_scored=0

    def load(self):
        if self.model is not None:
            return
        start=time.perf_counter()
        import torch
        from transformers import AutoTokenizer,AutoModelForSequenceClassification
        torch.set_num_threads(self.config['threads'])
        path=ROOT/'tmp/models'/('models--'+self.config['reranker_model'].replace('/','--'))/'snapshots'/self.config['reranker_revision']
        if not (path/'model.safetensors').exists():
            raise ValueError('Falta reranker. Ejecute python -m retrieval.optimized download-reranker.')
        self.tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
        self.model=AutoModelForSequenceClassification.from_pretrained(path,local_files_only=True,trust_remote_code=False).eval()
        self.load_seconds=time.perf_counter()-start

    def rerank(self,question,hits):
        self.load()
        import torch
        from .core import embedding_text
        q=self.tokenizer.encode(question,add_special_tokens=False)
        if len(q)>128:
            raise ValueError('Reranking admite hasta 128 tokens de pregunta; no se truncará.')
        budget=self.config['reranker_window']-len(q)-self.tokenizer.num_special_tokens_to_add(pair=True)
        stride=budget-self.config['reranker_overlap']
        if stride<=0:
            raise ValueError('Ventana/overlap incompatible.')
        features,owners=[],[]
        for owner,hit in enumerate(hits):
            ids=self.tokenizer.encode(embedding_text(hit['chunk']),add_special_tokens=False)
            for offset in range(0,max(1,len(ids)),stride):
                piece=ids[offset:offset+budget]
                combined=self.tokenizer.build_inputs_with_special_tokens(q,piece)
                features.append({'input_ids':combined,'attention_mask':[1]*len(combined)})
                owners.append(owner)
                if offset+budget>=len(ids):
                    break
        scores=[float('-inf')]*len(hits)
        with torch.inference_mode():
            for i in range(0,len(features),self.config['reranker_batch_size']):
                batch=self.tokenizer.pad(features[i:i+self.config['reranker_batch_size']],padding=True,return_tensors='pt')
                logits=self.model(**batch).logits.reshape(-1).tolist()
                for owner,score in zip(owners[i:i+len(logits)],logits):
                    scores[owner]=max(scores[owner],score)
        self.windows_scored+=len(features)
        return sorted([dict(h,base_score=h['score'],score=s,rerank_windows=owners.count(i)) for i,(h,s) in enumerate(zip(hits,scores))],
            key=lambda h:(-h['score'],h['chunk']['id']))
