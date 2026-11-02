"""Technical recovery only: request observability and equivalent schema factoring."""
import argparse
import copy
import hashlib
import json
import time
from urllib.parse import urlsplit, urlunsplit

from experiments.phase43_top20_e2e import ROOT, BASE as ORIGINAL, PROMPT, read, sha, verify
from generation.provider import GeminiProvider
from retrieval.core import write_json
from generation.contracts import parse_wire

BASE=ROOT/'data/phase43r_top20_recovery'


IDENTIFIER_FIELDS={'chunk_id','evidence_id','source_evidence_id'}


def transport_schema(schema):
    """Delegate ONLY exact source-ID membership to the unchanged local contract."""
    result=copy.deepcopy(schema)
    def walk(node,field=None):
        if isinstance(node,list):
            for x in node:walk(x,field)
        if not isinstance(node,dict):return
        if field in IDENTIFIER_FIELDS and 'enum' in node:
            if node.get('type')!='string':raise ValueError('Unexpected ID schema')
            del node['enum']
        for k,v in node.items():
            if k=='properties':
                for name,child in v.items():walk(child,name)
            else:walk(v,field)
    walk(result)
    return result


def enforce_identifier_enums(raw,original_schema):
    """Exact technical membership, before any frozen normalization; no NLP."""
    value=parse_wire(raw)
    def walk(node,val,field=None):
        if not isinstance(node,dict):return
        if field in IDENTIFIER_FIELDS and 'enum' in node:
            if type(val) is not str or val not in node['enum']:raise ValueError('identifier_outside_original_enum:'+str(field))
        if isinstance(val,dict):
            for key,child in node.get('properties',{}).items():
                if key in val:walk(child,val[key],key)
        elif isinstance(val,list):
            for child in val:walk(node.get('items',{}),child,field)
    walk(original_schema,value)
    return value


def factor_schema(schema):
    """Factor repeated exact enum schemas; preserve all accepted JSON values."""
    result=copy.deepcopy(schema);definitions={};seen={}
    def walk(node):
        if isinstance(node,list):return [walk(n) for n in node]
        if not isinstance(node,dict):return node
        if 'enum' in node and len(node['enum'])>10:
            key=json.dumps(node,sort_keys=True,separators=(',',':'))
            if key not in seen:
                name='enum_'+hashlib.sha256(key.encode()).hexdigest()[:12]
                seen[key]=name;definitions[name]=copy.deepcopy(node)
            return {'$ref':'#/$defs/'+seen[key]}
        return {k:walk(v) for k,v in node.items()}
    result=walk(result)
    if definitions:result['$defs']=definitions
    if expand_schema(result)!=schema:raise ValueError('Schema language changed')
    return result


def expand_schema(schema):
    defs=schema.get('$defs',{})
    def expand(node):
        if isinstance(node,list):return [expand(n) for n in node]
        if not isinstance(node,dict):return node
        if '$ref' in node:
            if set(node)!= {'$ref'} or not node['$ref'].startswith('#/$defs/'):raise ValueError('Unsupported ref')
            return expand(defs[node['$ref'][8:]])
        return {k:expand(v) for k,v in node.items() if k!='$defs'}
    return expand(schema)


def partition_schema(schema):
    """Equivalent union of enum sets; retains every exact allowed value."""
    def walk(node):
        if isinstance(node,list):return [walk(n) for n in node]
        if not isinstance(node,dict):return node
        if 'enum' in node and len(node['enum'])>50:
            return {'anyOf':[{**copy.deepcopy(node),'enum':node['enum'][i:i+50]} for i in range(0,len(node['enum']),50)]}
        return {k:walk(v) for k,v in node.items()}
    result=walk(schema)
    def restore(node):
        if isinstance(node,list):return [restore(n) for n in node]
        if not isinstance(node,dict):return node
        if set(node)=={'anyOf'}:
            branches=node['anyOf'];first=branches[0]
            assert all({k:v for k,v in b.items() if k!='enum'}=={k:v for k,v in first.items() if k!='enum'} for b in branches)
            return {**first,'enum':[v for b in branches for v in b['enum']]}
        return {k:restore(v) for k,v in node.items()}
    if restore(result)!=schema:raise ValueError('Enum partition not equivalent')
    return result


def instrument(provider,folder,pad_bytes=None):
    folder.mkdir(parents=True,exist_ok=True)
    counter=[0]
    def request_hook(request):
        counter[0]+=1
        target=folder/f'http_{counter[0]:02}'
        body=request.content
        if pad_bytes and len(body)<pad_bytes:
            import httpx
            body=body+b' '*(pad_bytes-len(body))
            request._content=body
            request.stream=httpx.ByteStream(body)
            request.headers['Content-Length']=str(len(body))
        # The body is authorized source/question/config data; auth is in headers.
        # Do not persist any headers other than an explicit non-secret allowlist.
        (target.with_suffix('.request.json')).write_bytes(body)
        parts=urlsplit(str(request.url))
        write_json(target.with_suffix('.request_metadata.json'),{
            'method':request.method,'url':urlunsplit((parts.scheme,parts.netloc,parts.path,'','')),
            'headers':{k:v for k,v in request.headers.items() if k.lower() in ['content-type','content-length','user-agent','x-goog-api-client']},
            'body_bytes':len(body),'body_sha256':hashlib.sha256(body).hexdigest(),
            'authentication_headers_intentionally_not_recorded':True})
    def response_hook(response):
        response.read()
        target=folder/f'http_{counter[0]:02}'
        (target.with_suffix('.response.json')).write_bytes(response.content)
        write_json(target.with_suffix('.response_metadata.json'),{
            'status_code':response.status_code,'body_bytes':len(response.content),
            'headers':{k:v for k,v in response.headers.items() if k.lower() in ['content-type','server','retry-after','x-request-id','x-goog-request-id']}})
    provider.client._api_client._httpx_client.event_hooks['request'].append(request_hook)
    provider.client._api_client._httpx_client.event_hooks['response'].append(response_hook)


def verify_history():
    verify(read(ORIGINAL/'protected_before.json'));verify(read(ORIGINAL/'manifest.json')['artifact_sha256'])
    expected=read(BASE/'protected.json') if (BASE/'protected.json').exists() else None
    if expected:verify(expected)


def init():
    if BASE.exists():raise RuntimeError('No overwrite')
    verify_history()
    protected=dict(read(ORIGINAL/'protected_before.json'))
    protected.update(read(ORIGINAL/'manifest.json')['artifact_sha256'])
    protected[(ORIGINAL/'manifest.json').relative_to(ROOT).as_posix()]=sha(ORIGINAL/'manifest.json')
    write_json(BASE/'protected.json',protected)
    print('Historical Phase43 protected',len(protected))


def diagnostic(cid,variant):
    verify_history()
    source=ORIGINAL/'cases'/cid/'stage2'
    folder=BASE/'diagnosis'/cid/variant
    if folder.exists():raise RuntimeError('No diagnostic replay')
    folder.mkdir(parents=True)
    schema=read(source/'schema.json')
    if variant=='factored':schema=factor_schema(schema)
    elif variant=='partitioned':schema=partition_schema(schema)
    elif variant=='delegated_ids':schema=transport_schema(schema)
    elif variant not in ['original','expanded_control']:raise ValueError('Unknown variant')
    write_json(folder/'input.json',read(source/'input.json'));write_json(folder/'schema.json',schema)
    write_json(folder/'reservation.json',{'purpose':'technical_400_diagnosis_only','variant':variant,
        'source':source.relative_to(ROOT).as_posix(),'input_sha256':sha(source/'input.json'),
        'same_model_prompt_payload_config':True,'semantic_schema_equivalence':variant!='delegated_ids',
        'effective_contract_preserved_with_exact_local_membership':True,
        'equivalence_check':'exact enum union restoration' if variant=='partitioned' else 'exact ref expansion'})
    cfg=read(ORIGINAL/'config.json');provider=GeminiProvider(cfg)
    try:
        provider.discover(folder/'availability.json')
        padding=len((BASE/'diagnosis'/cid/'original/http_01.request.json').read_bytes()) if variant=='delegated_ids' else None
        instrument(provider,folder,padding)
        result=provider.generate(cfg['model'],read(source/'input.json'),PROMPT.read_text(encoding='utf8'),schema)
        write_json(folder/'result.json',result)
        if result.get('raw_text'):
            try:
                enforce_identifier_enums(result['raw_text'],read(source/'schema.json'))
                membership={'valid':True,'errors':[]}
            except (ValueError,TypeError) as exc:membership={'valid':False,'errors':[str(exc)]}
            write_json(folder/'original_membership_validation.json',membership)
        print(cid,variant,result['status'],result.get('error'),flush=True)
    finally:provider.close()
    verify_history()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['init','diagnose'])
    parser.add_argument('--id',default='rev1-direct-01');parser.add_argument('--variant',default='original');args=parser.parse_args()
    if args.action=='init':init()
    else:diagnostic(args.id,args.variant)
