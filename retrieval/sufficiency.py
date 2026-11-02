"""Experimental evidence gate. No generation and no cosine decision feature."""
import argparse
import hashlib
import json
import math
import re
import sys
import time
import unicodedata

from .core import ROOT,load_chunks,load_config,write_json,digest


def config():
    return json.loads((ROOT/'config/sufficiency.json').read_text(encoding='utf8'))


def verify_freeze():
    frozen=json.loads((ROOT/'data/phase22/frozen_manifest.json').read_text(encoding='utf8'))
    for name,expected in frozen['files'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=expected:
            raise ValueError(f'Frozen pilot input changed: {name}')


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD',text.lower()) if not unicodedata.combining(c))


def explicit_request(question):
    text=fold(question)
    match=re.search(r'pagina\s+(\d+)',text)
    return {'page':int(match.group(1)) if match else None,
        'modality':'visual' if re.search(r'\b(grafico|imagen|barra|barras)\b',text) else ('table' if 'tabla' in text else 'text'),
        'requires_column_association':'tabla' in text}


def public_question(row):
    """An explicit boundary: no category, gold, labels, related IDs or gold quotes."""
    return {'question':row['question'],'parts':[
        {'question':p['question'],'hypothesis_template':p['hypothesis_template']} for p in row['parts']]}


class EvidenceGate:
    def __init__(self,chunks,coverage):
        self.by_id={c['id']:c for c in chunks};self.coverage=coverage
        self.blocked_pages={p for c in chunks if not c['relational_eligible'] for p in c['pages']}

    def check(self,question,hits):
        reasons=[];request=explicit_request(question)
        if not hits:reasons.append('no_eligible_chunks')
        for h in hits:
            c=h.get('chunk',{});original=self.by_id.get(c.get('id'))
            if original is None or {k:v for k,v in c.items() if k!='_retrieval'}!=original:
                reasons.append('integrity_or_provenance_mismatch')
            elif not c['relational_eligible']:
                reasons.append('ineligible_chunk')
        if request['modality']=='visual' and request['page'] in self.coverage['informative_images_not_extracted_pages']:
            reasons.append('explicit_visual_not_ingested')
        if request['modality']=='table' and request['page'] in self.blocked_pages:
            reasons.append('requested_page_contains_blocked_table_relationships')
        return {'blocked':bool(reasons),'reasons':sorted(set(reasons)),
            'request':request,'pass_does_not_establish_sufficiency':True}


class SpanQA:
    def __init__(self,cfg):
        from transformers import AutoTokenizer,AutoModelForQuestionAnswering
        import torch
        start=time.perf_counter();self.cfg=cfg;torch.set_num_threads(cfg['threads'])
        path=ROOT/'tmp/sufficiency-models/qa'/cfg['qa']['revision']
        self.tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
        self.model=AutoModelForQuestionAnswering.from_pretrained(path,local_files_only=True,trust_remote_code=False).eval()
        self.load_seconds=time.perf_counter()-start
        self.parameter_count=sum(p.numel() for p in self.model.parameters())
        self.windows=0

    def extract(self,question,hits):
        import torch
        import numpy as np
        if len(self.tokenizer.encode(question,add_special_tokens=False))>128:
            raise ValueError('Question part exceeds 128 tokens; no silent truncation.')
        features=[];metadata=[]
        for h in hits:
            c=h['chunk'];text=c['text']
            encoded=self.tokenizer(question,text,truncation='only_second',max_length=self.cfg['window'],
                stride=self.cfg['overlap'],return_offsets_mapping=True,return_overflowing_tokens=True)
            for i,ids in enumerate(encoded['input_ids']):
                seq=encoded.sequence_ids(i);offsets=encoded['offset_mapping'][i]
                context=[j for j,s in enumerate(seq) if s==1]
                features.append({k:encoded[k][i] for k in ('input_ids','attention_mask','token_type_ids') if k in encoded})
                metadata.append((c,offsets,context))
        best=None
        with torch.inference_mode():
            for base in range(0,len(features),self.cfg['batch_size']):
                batch=self.tokenizer.pad(features[base:base+self.cfg['batch_size']],return_tensors='pt')
                output=self.model(**batch)
                for j,(s,e) in enumerate(zip(output.start_logits.cpu().numpy(),output.end_logits.cpu().numpy())):
                    c,offsets,context=metadata[base+j]
                    if not context:continue
                    indices=np.asarray(context);scores=s[indices,None]+e[None,indices]
                    valid=(indices[None,:]>=indices[:,None]) & (indices[None,:]-indices[:,None]<self.cfg['max_answer_tokens'])
                    scores=np.where(valid,scores,-np.inf)
                    a,b=np.unravel_index(np.argmax(scores),scores.shape)
                    start,end=offsets[indices[a]][0],offsets[indices[b]][1]
                    margin=float(scores[a,b]-s[0]-e[0])
                    if not math.isfinite(margin):raise ValueError('Nonfinite QA margin.')
                    if best is None or margin>best['qa_margin']:
                        lo,hi=offsets[context[0]][0],offsets[context[-1]][1]
                        headers=list(dict.fromkeys(c.get(k) for k in ('section','subsection','program') if c.get(k)))
                        best={'qa_margin':margin,'chunk_id':c['id'],'chunk_sha256':c['chunk_sha256'],
                            'pages':c['pages'],'start':start,'end':end,'extracted_span':c['text'][start:end],
                            'premise':'\n'.join(headers)+'\n\n'+c['text'][lo:hi]}
        self.windows+=len(features)
        return best


class Entailment:
    def __init__(self,cfg,key):
        import torch
        from transformers import AutoTokenizer,AutoModelForSequenceClassification
        start=time.perf_counter();self.cfg=cfg;item=cfg[key]
        path=ROOT/'tmp/sufficiency-models'/key/item['revision']
        self.tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
        self.model=AutoModelForSequenceClassification.from_pretrained(path,local_files_only=True,trust_remote_code=False).float().eval()
        self.labels={str(v).lower():int(k) for k,v in self.model.config.id2label.items()}
        if set(self.labels)!=set(['entailment','neutral','contradiction']):
            raise ValueError(f'Unknown NLI labels: {self.labels}')
        self.load_seconds=time.perf_counter()-start
        self.parameter_count=sum(p.numel() for p in self.model.parameters());self.windows=0

    def margin(self,premise,hypothesis):
        import torch
        h=self.tokenizer.encode(hypothesis,add_special_tokens=False,verbose=False)
        if len(h)>192:raise ValueError('Hypothesis exceeds 192 tokens; no truncation.')
        p=self.tokenizer.encode(premise,add_special_tokens=False,verbose=False)
        budget=512-len(h)-self.tokenizer.num_special_tokens_to_add(pair=True)
        features=[]
        for offset in range(0,max(1,len(p)),budget-64):
            ids=self.tokenizer.build_inputs_with_special_tokens(p[offset:offset+budget],h)
            feature={'input_ids':ids,'attention_mask':[1]*len(ids)}
            if 'token_type_ids' in self.tokenizer.model_input_names:
                feature['token_type_ids']=self.tokenizer.create_token_type_ids_from_sequences(p[offset:offset+budget],h)
            features.append(feature)
            if offset+budget>=len(p):break
        margins=[]
        with torch.inference_mode():
            for i in range(0,len(features),self.cfg['batch_size']):
                batch=self.tokenizer.pad(features[i:i+self.cfg['batch_size']],return_tensors='pt')
                logits=self.model(**batch).logits.tolist()
                for row in logits:
                    m=row[self.labels['entailment']]-max(row[self.labels['neutral']],row[self.labels['contradiction']])
                    if not math.isfinite(m):raise ValueError('Nonfinite NLI margin.')
                    margins.append(m)
        self.windows+=len(features)
        return max(margins)


class SufficiencyEvaluator:
    def __init__(self,cfg,gate,candidate):
        if candidate not in cfg['candidates']:raise ValueError('Unknown candidate.')
        self.gate,self.candidate,self.cfg=gate,candidate,cfg
        self.qa=SpanQA(cfg) if candidate!='controls_only' else None
        self.nli=Entailment(cfg,'nli_small' if candidate.endswith('small') else 'nli_base') if candidate.startswith('qa_nli') else None

    def features(self,request,hits):
        start=time.perf_counter();control=self.gate.check(request['question'],hits)
        parts=[]
        if not control['blocked'] and self.qa:
            for part in request['parts']:
                evidence=self.qa.extract(part['question'],hits)
                if evidence is None:break
                if self.nli:
                    hypothesis=part['hypothesis_template'].replace('{answer}',evidence['extracted_span'])
                    evidence['hypothesis']=hypothesis
                    evidence['nli_margin']=self.nli.margin(evidence['premise'],hypothesis)
                evidence.pop('premise')
                parts.append(evidence)
        complete=len(parts)==len(request['parts']) and bool(parts)
        return {'candidate':self.candidate,'controls':control,'parts':parts,
            'qa_margin':min(p['qa_margin'] for p in parts) if complete else None,
            'nli_margin':min(p['nli_margin'] for p in parts) if complete and self.nli else None,
            'evaluator_seconds':time.perf_counter()-start}


def decide(features,operating_point):
    if features['controls']['blocked']:
        return {'decision':'abstain','reason_codes':features['controls']['reasons'],'candidate':features['candidate']}
    if features['qa_margin'] is None:
        return {'decision':'abstain','reason_codes':['semantic_sufficiency_unverified'],'candidate':features['candidate']}
    accepted=features['qa_margin']>=operating_point['qa_margin']
    if operating_point.get('nli_margin') is not None:
        accepted &= features['nli_margin'] is not None and features['nli_margin']>=operating_point['nli_margin']
    return {'decision':'attempt_answer' if accepted else 'abstain',
        'reason_codes':['experimental_all_requested_parts_supported' if accepted else 'experimental_semantic_support_not_established'],
        'candidate':features['candidate'],'experimental':True,'not_a_truth_probability':True,
        'evidence':[{'chunk_id':p['chunk_id'],'chunk_sha256':p['chunk_sha256'],'pages':p['pages'],
                     'start':p['start'],'end':p['end']} for p in features['parts']]}


def main():
    parser=argparse.ArgumentParser(description='Experimental sufficiency decision only; no response generation')
    parser.add_argument('question');parser.add_argument('--candidate',choices=config()['candidates'],default='controls_only')
    parser.add_argument('--parts-file',help='JSON list of question and hypothesis_template; structured assisted mode')
    parser.add_argument('--output');args=parser.parse_args()
    verify_freeze()
    if args.candidate.startswith('qa_nli') and not args.parts_file:
        parser.error('QA+NLI requires explicit question-only hypothesis templates; automatic conversion is not validated.')
    cfg=load_config()
    from .search import SearchEngine
    from .embeddings import LocalEmbedder
    from .store import QdrantStore
    base=SearchEngine(cfg,QdrantStore(cfg),LocalEmbedder(cfg));response=base.search(args.question,5)
    pilot=json.loads((ROOT/'data/phase22/pilot.json').read_text(encoding='utf8'))
    if digest(base.chunks)!=pilot['corpus_fingerprint']:
        raise ValueError('Corpus differs from the calibrated pilot; refuse stale operating points.')
    gate=EvidenceGate(base.chunks,base.coverage)
    parts=json.loads((ROOT/args.parts_file).read_text(encoding='utf8')) if args.parts_file else [{'question':args.question,'hypothesis_template':''}]
    evaluator=SufficiencyEvaluator(config(),gate,args.candidate)
    features=evaluator.features({'question':args.question,'parts':parts},response['results'])
    operating=json.loads((ROOT/'data/phase22/operating_points.json').read_text(encoding='utf8'))[args.candidate]
    result={'question':args.question,**decide(features,operating),'features':features,
        'coverage':base.coverage,'retrieval':response,'generation_enabled':False}
    if args.output:write_json(ROOT/args.output,result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
    main()
