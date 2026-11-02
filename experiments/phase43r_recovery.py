"""Resume technical failures without changing any frozen semantic component."""
import argparse
import json
import math
import time

from experiments.phase43r_technical import BASE, ORIGINAL, ROOT, PROMPT, read, sha, verify, verify_history
from experiments.phase43r_technical import transport_schema, enforce_identifier_enums, instrument
from experiments.phase43_top20_e2e import index_snapshot
from generation.phase323 import service as transport
from generation.provider import GeminiProvider
from generation.phase324_presentation.literal_validator import grounding
from generation.phase323.renderer import render
from generation.phase324_presentation.table_headers import attach_headers
from generation.phase324_presentation.adjacent_context import attach
from retrieval.core import write_json


def validate(raw, schema, requirements, original, catalog):
    try:enforce_identifier_enums(raw,schema)
    except (ValueError,TypeError) as exc:
        return {'valid':False,'errors':[str(exc)],'output':None,'semantic_support_verified':False}
    return grounding(raw,requirements,original,catalog)


def public(validation,original,catalog):
    return attach(attach_headers(render(validation,original,catalog)),original,catalog) if validation['valid'] else None


class PacedProvider(GeminiProvider):
    """Conservative byte-estimate token reservations, independent of content quality."""
    def __init__(self,cfg):
        super().__init__(cfg)
        self.folder=None;self.original_hooks={k:list(v) for k,v in self.client._api_client._httpx_client.event_hooks.items()}

    def generate(self,model,payload,prompt,schema):
        wire=transport_schema(schema)
        folder=self.folder/'stage2'
        write_json(folder/'wire_schema.json',wire)
        path=BASE/'pacing_ledger.json'
        ledger=read(path) if path.exists() else []
        # An estimate for pacing only, never used as reported SDK usage or evidence.
        estimated=math.ceil(len((json.dumps(payload,ensure_ascii=False,separators=(',',':'))+prompt+json.dumps(wire,ensure_ascii=False)).encode())/2)
        if estimated>200000:raise RuntimeError('Input pacing estimate exceeds budget; operator review, no request sent')
        started=time.perf_counter()
        while True:
            now=time.time();recent=[r for r in ledger if now-r['timestamp']<65]
            if sum(r['reservation'] for r in recent)+estimated<=200000:break
            wait=max(.05,min(r['timestamp']+65-now for r in recent))
            print('TECHNICAL_PACING',self.folder.name,round(wait,2),flush=True);time.sleep(wait)
        sequence=len(list((folder/'http_logs').glob('*/request_marker.json')))+1
        httpfolder=folder/'http_logs'/f'{sequence:02}'
        write_json(httpfolder/'request_marker.json',{'estimated_input_tokens_for_pacing_only':estimated,
            'estimate_method':'ceil(UTF8_payload_prompt_wire_schema_bytes/2)',
            'observed_API_quota_tokens_per_minute':250000,'conservative_reservation_budget':200000,
            'window_seconds':65,'wait_seconds':time.perf_counter()-started})
        self.client._api_client._httpx_client.event_hooks={k:list(v) for k,v in self.original_hooks.items()}
        instrument(self,httpfolder)
        entry={'timestamp':time.time(),'case_id':self.folder.name,'reservation':estimated,'source':'conservative_byte_estimate'}
        ledger.append(entry);write_json(path,ledger)
        result=super().generate(model,payload,prompt,wire)
        actual=(result.get('usage') or {}).get('prompt_token_count')
        if actual is not None:entry.update(actual_SDK_input_tokens=actual,reservation=max(estimated,actual))
        write_json(path,ledger)
        return result


def prepare():
    verify_history()
    if (BASE/'cases.json').exists():raise RuntimeError('Already prepared')
    rows=read(ORIGINAL/'cases.json')['cases']
    write_json(BASE/'cases.json',{'dataset_role':'DEVELOPMENT / REGRESSION SET','cases':rows,
        'reuse_policy':'All six successful Phase43 public outputs reused exactly; first successful diagnostic reused; only technical errors retried.'})
    snap=index_snapshot()
    if snap!=read(ORIGINAL/'index_after.json'):raise RuntimeError('Index changed')
    write_json(BASE/'index_before.json',snap)
    for c in rows:
        source=ORIGINAL/'cases'/c['id'];previous=read(source/'result.json')
        if previous['status']=='ok':
            write_json(BASE/'cases'/c['id']/'result.json',{**previous,'recovery_origin':'reused_original_success',
                'original_result_sha256':sha(source/'result.json'),'original_result_path':(source/'result.json').relative_to(ROOT).as_posix(),
                'new_generation_calls':0})
    # Diagnostic answer is the FIRST completed generation for this previously failed case.
    cid='rev1-direct-01';folder=BASE/'cases'/cid;source=ORIGINAL/'cases'/cid
    diagnostic=BASE/'diagnosis'/cid/'delegated_ids';result=read(diagnostic/'result.json')
    if result['status']!='ok' or result.get('finish_reason')!='STOP':raise RuntimeError('Diagnostic not complete; cannot reuse')
    start=time.perf_counter();original=read(source/'input.json');catalog=read(source/'evidence_catalog.json')
    validation=validate(result['raw_text'],read(source/'stage2/schema.json'),read(source/'requirements_projection.json'),original,catalog)
    stage={**result,'status':'ok' if validation['valid'] else 'validation_error','validation':validation,
        'stage':'stage2','model':read(ORIGINAL/'config.json')['model'],'provider':'gemini',
        'stage_seconds':result['seconds'],'api_seconds':result['seconds'],'attempt_count':1,
        'tokens_reported':{k:(result.get('usage') or {}).get(k,0) or 0 for k in ['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']},
        'attempts_without_usage':int(not result.get('usage')),'api_errors':[],'estimated_cost':None}
    write_json(folder/'stage2/result.json',stage)
    output=public(validation,original,catalog)
    write_json(folder/'result.json',{**next(c for c in rows if c['id']==cid),'status':stage['status'],'public_output':output,
        'stage1_calls':0,'stage2':stage,'end_to_end_seconds':result['seconds']+time.perf_counter()-start,
        'recovery_origin':'first_completed_technical_diagnostic','diagnostic_source':diagnostic.relative_to(ROOT).as_posix(),
        'new_generation_calls':1,'original_result_path':(source/'result.json').relative_to(ROOT).as_posix(),
        'original_result_sha256':sha(source/'result.json'),'technical_retry_reason':'original HTTP400; source-ID membership enforcement delegated without changing effective contract'})
    print('Prepared 50: six original successes + first completed diagnostic; remaining 43 technical retries',flush=True)


def freeze():
    verify_history()
    if not read(BASE/'local_tests.json')['all_passed']:raise RuntimeError('Tests not passed')
    paths=[ROOT/'experiments/phase43r_technical.py',ROOT/'experiments/phase43r_recovery.py',ROOT/'reports/phase43r_400_diagnosis.md',BASE/'local_tests.json',BASE/'cases.json',BASE/'protected.json',BASE/'index_before.json']
    paths+=list((ROOT/'tests_phase43r').glob('*.py'))+list((BASE/'diagnosis').rglob('*.json'))
    write_json(BASE/'frozen_manifest.json',{'files':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},
        'semantic_configuration_source':'data/phase43_top20_e2e/config.json','semantic_components_modified':False,
        'wire_change':'Source-ID enums enforced before frozen validator rather than Gemini grammar',
        'effective_contract_ID_sets_unchanged':True,'pacing_only_change':{'window_seconds':65,'budget':200000,'API_observed_quota':250000}})


def run():
    verify_history();verify(read(BASE/'frozen_manifest.json')['files'])
    cfg=read(ORIGINAL/'config.json');provider=PacedProvider(cfg);transport.BASE=BASE
    try:
        path=BASE/('model_availability_'+str(time.time_ns())+'.json');provider.discover(path)
        if cfg['model'] not in provider.discovered:raise RuntimeError('Frozen model unavailable; no fallback')
        runner=transport.StageRunner(provider,cfg)
        for c in read(BASE/'cases.json')['cases']:
            folder=BASE/'cases'/c['id'];source=ORIGINAL/'cases'/c['id']
            progress_path=BASE/'progress.json';progress=read(progress_path) if progress_path.exists() else {}
            latest=ROOT/progress[c['id']] if c['id'] in progress else folder/'result.json'
            if latest.exists():
                if read(latest)['status']!='technical_error':continue
                # New manually invoked run may retry a technical failure, never
                # a completed generation. Keep all prior technical episodes.
                episode=2
                while (BASE/'cases'/(c['id']+f'--technical-{episode:02}')).exists():episode+=1
                folder=BASE/'cases'/(c['id']+f'--technical-{episode:02}')
            verify(read(BASE/'frozen_manifest.json')['files'])
            start=time.perf_counter();original=read(source/'input.json');catalog=read(source/'evidence_catalog.json')
            requirements=read(source/'requirements_projection.json');schema=read(source/'stage2/schema.json')
            provider.folder=folder
            stage=runner.stage(folder,'stage2',read(source/'stage2_payload.json'),PROMPT.read_text(encoding='utf8'),schema,
                lambda raw:validate(raw,schema,requirements,original,catalog))
            output=public(stage['validation'],original,catalog) if stage['status']=='ok' else None
            write_json(folder/'result.json',{**c,'status':stage['status'],'public_output':output,'stage1_calls':0,'stage2':stage,
                'end_to_end_seconds':time.perf_counter()-start,'recovery_origin':'technical_retry',
                'original_result_path':(source/'result.json').relative_to(ROOT).as_posix(),'original_result_sha256':sha(source/'result.json'),
                'technical_retry_reason':'original HTTP400 without completed output','new_generation_calls':stage['attempt_count']})
            progress[c['id']]=(folder/'result.json').relative_to(ROOT).as_posix();write_json(progress_path,progress)
            if stage['status']=='technical_error':
                write_json(BASE/'execution_stop.json',{'case_id':c['id'],'reason':'technical_retry_exhausted_or_non_retryable','errors':stage.get('api_errors'),
                    'preserve_progress':True,'automatic_replay':False});break
    finally:provider.close()
    verify_history();verify(read(BASE/'frozen_manifest.json')['files'])
    after=index_snapshot();write_json(BASE/'index_after.json',after)
    if after!=read(BASE/'index_before.json'):raise RuntimeError('Index changed')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['prepare','freeze','run']);a=p.parse_args()
    {'prepare':prepare,'freeze':freeze,'run':run}[a.command]()
