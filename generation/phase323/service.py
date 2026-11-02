"""Frozen, two-stage known-case regression. No retrieval or quality-driven retries."""
import argparse
import hashlib
import json
import random
import time
from datetime import datetime, timezone

from retrieval.core import ROOT, write_json
from generation.provider import GeminiProvider
from generation.transport import retry_delay
from generation.evaluation import manifest, verify
from . import requirements, validator
from .contracts import requirements_schema, grounding_schema
from .evidence_catalog import build
from .renderer import render
from .projection import project

BASE = ROOT/'data/phase323'
PROBLEM_IDS = ['multichunk-10','multichunk-08','direct-09','paraphrase-01',
    'figures_units_dates-02','figures_units_dates-09','multichunk-04','multichunk-05','multichunk-07']


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    if (BASE/'cases.json').exists():
        raise RuntimeError('Already prepared; no overwrite.')
    rows = []
    smoke = read(ROOT/'data/phase3/smoke_questions.json')['questions']
    phase31 = {q['id']:q for q in read(ROOT/'data/phase31/evaluation_questions.json')['questions']}
    labels31 = read(ROOT/'data/phase31/evaluation_labels.json')['labels']
    for group, items in [('smoke',smoke), ('phase31',[phase31[i] for i in PROBLEM_IDS])]:
        for question in items:
            source = ROOT/('data/phase3' if group=='smoke' else 'data/phase31')/'cases'/question['id']
            original = read(source/'input.json')
            folder = BASE/'cases'/(group+'--'+question['id'])
            write_json(folder/'historical_input.json', original)
            write_json(folder/'stage1/input.json', requirements.payload(original['question']))
            write_json(folder/'evidence_catalog.json', build(original))
            write_json(folder/'historical_retrieval.json', read(source/'retrieval.json'))
            label = question if group=='smoke' else labels31[question['id']]
            rows.append({'id':folder.name,'historical_id':question['id'],'group':group,
                         'question':original['question'],'category':question['category'],
                         'historical_B':label['top5_sufficient'],
                         'gold_disputed':group=='phase31' and question['id']=='multichunk-08',
                         'historical_input':str((source/'input.json').relative_to(ROOT)).replace('\\','/'),
                         'historical_input_sha256':sha(source/'input.json')})
    assert len(rows)==27
    write_json(BASE/'cases.json', {'known_regression_only':True,'cases':rows})
    files = [BASE/'cases.json']+list((BASE/'cases').glob('*/historical_input.json'))+list((BASE/'cases').glob('*/historical_retrieval.json'))+list((BASE/'cases').glob('*/evidence_catalog.json'))+list((BASE/'cases').glob('*/stage1/input.json'))
    manifest(BASE/'prepared_manifest.json',files,generation_calls=0,phase='historical_contexts_and_catalogs_before_generation')
    print('PREPARED_27_KNOWN_CASES',flush=True)


def freeze():
    verify(BASE/'prepared_manifest.json')
    if not read(BASE/'historical_integrity_before_generation.json')['all_unchanged']:
        raise ValueError('Historical integrity must pass before calls.')
    tests = read(BASE/'test_results_before_generation.json')
    if not tests['all_passed'] or tests['total_tests']<196:
        raise ValueError('All local suites must pass before calls.')
    files = list((ROOT/'generation/phase323').glob('*.py'))+list((ROOT/'generation/prompts').glob('phase323_*.txt'))+list((ROOT/'tests_phase323').glob('*.py'))
    files += [ROOT/'config/generation_phase323.json',ROOT/'generation/provider.py',ROOT/'generation/transport.py',
              ROOT/'generation/table_citations.py',ROOT/'data/chunks.jsonl',ROOT/'data/pages.jsonl',
              ROOT/'generation/system_prompt.txt',ROOT/'config/generation.json',ROOT/'config/evaluation_phase31.json',
              BASE/'prepared_manifest.json',BASE/'test_results_before_generation.json']
    files += list((ROOT/'generation/phase321').glob('*.py')) + list((ROOT/'generation/phase322').glob('*.py'))
    files += [ROOT/'generation/prompts/phase32_grounding.txt'] + list((ROOT/'generation/phase32').glob('*.py'))
    files += [BASE/'protocol.json', BASE/'protected_before.json',
              BASE/'historical_integrity_before_generation.json', ROOT/'PHASE323.md']
    manifest(BASE/'frozen_manifest.json',files,phase='two_stage_code_config_prompts_before_generation',generation_calls=0)
    print('FROZEN_BEFORE_GENERATION',flush=True)


class StageRunner:
    def __init__(self, provider, cfg):
        self.provider, self.cfg = provider, cfg
        self.previous = 0.0
        self.rng = random.Random(3201)
        self.credentials_blocked = False

    def stage(self, folder, stage, input_payload, prompt, schema, validate):
        target = folder/stage
        if (target/'result.json').exists():
            return read(target/'result.json')
        if list((target/'attempts').glob('*/reservation.json')):
            raise RuntimeError('Unresolved attempt reservation: manual audit required; no blind replay.')
        write_json(target/'input.json',input_payload)
        write_json(target/'schema.json',schema)
        started = time.perf_counter()
        last = None
        for attempt in range(1,self.cfg['max_attempts_per_case']+1):
            if self.credentials_blocked:
                last={'status':'api_error','error':{'type':'CredentialsUnavailable','code':None,'message':'previous 401/403; no further requests'},'usage':None,'seconds':0};break
            if len(list((BASE/'cases').glob('*/stage*/attempts/*/reservation.json'))) >= self.cfg['global_attempt_limit']:
                last={'status':'api_error','error':{'type':'AttemptLimit','code':None,'message':'global attempt limit'},'usage':None,'seconds':0};break
            pause=max(0,self.cfg['minimum_request_interval_seconds']-(time.perf_counter()-self.previous))
            if pause:time.sleep(pause)
            af=target/'attempts'/f'{attempt:02}'
            af.mkdir(parents=True,exist_ok=True)
            with (af/'reservation.json').open('x',encoding='utf-8') as f:
                json.dump({'started_at_utc':datetime.now(timezone.utc).isoformat(),'model':self.cfg['model'],
                           'input_sha256':sha(target/'input.json'),'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),
                           'schema_sha256':sha(target/'schema.json'),'http_attempts':1},f)
            self.previous=time.perf_counter()
            last=self.provider.generate(self.cfg['model'],input_payload,prompt,schema)
            write_json(af/'result.json',last)
            if last.get('raw_text') is not None:(af/'raw_text.txt').write_text(last['raw_text'],encoding='utf-8')
            if last.get('raw_response') is not None:write_json(af/'raw_response.json',last['raw_response'])
            if last['status']!='api_error':break
            if last['error'].get('code') in (401,403):self.credentials_blocked=True
            delay=retry_delay(last['error'],attempt,self.cfg)
            if delay is None:break
            delay+=self.rng.uniform(0,self.cfg['jitter_seconds'])
            write_json(af/'retry.json',{'reason':'availability_only','wait_seconds':delay})
            time.sleep(delay)
        if last['status']=='api_error':last=dict(last,status='technical_error')
        elif last.get('finish_reason')!='STOP':
            last=dict(last,status='structured_output_error',validation={'valid':False,'errors':['incomplete_or_blocked_generation'],'output':None})
        else:
            val=validate(last['raw_text'])
            last=dict(last,status='ok' if val['valid'] else 'validation_error',validation=val)
        attempts=[read(p) for p in sorted((target/'attempts').glob('*/result.json'))]
        usage={key:sum((a.get('usage') or {}).get(key,0) or 0 for a in attempts) for key in ['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']}
        last.update(stage=stage,model=self.cfg['model'],provider='gemini',stage_seconds=time.perf_counter()-started,
                    api_seconds=sum(a['seconds'] for a in attempts),attempt_count=len(attempts),tokens_reported=usage,
                    attempts_without_usage=sum(not a.get('usage') for a in attempts),
                    api_errors=[a['error'] for a in attempts if a.get('error')],estimated_cost=None,
                    cost_note='SDK usage provides tokens, not monetary billing or applicable unit prices; no assumed price.')
        write_json(target/'result.json',last)
        print(folder.name,stage,last['status'],len(attempts),flush=True)
        return last


def run():
    verify(BASE/'frozen_manifest.json');verify(BASE/'prepared_manifest.json')
    cfg=read(ROOT/'config/generation_phase323.json')
    provider=GeminiProvider(cfg)
    try:
        provider.discover(BASE/'model_availability.json')
        if cfg['model'] not in provider.discovered:raise ValueError('Fixed Gemini model not available; no fallback.')
        runner=StageRunner(provider,cfg)
        for case in read(BASE/'cases.json')['cases']:
            folder=BASE/'cases'/case['id']
            if (folder/'result.json').exists():continue
            verify(BASE/'frozen_manifest.json');verify(BASE/'prepared_manifest.json')
            start=time.perf_counter()
            p1=read(folder/'stage1/input.json')
            r1=runner.stage(folder,'stage1',p1,(ROOT/'generation/prompts/phase323_requirements.txt').read_text(encoding='utf-8'),
                requirements_schema([s['segment_id'] for s in p1['question_segments']]),lambda raw:validator.requirements(raw,p1))
            output=None; r2=None
            if r1['status']=='ok':
                stage1_original=r1['validation']['output']
                frozen=project(stage1_original)
                write_json(folder/'requirements_stage1.json', stage1_original)
                path=folder/'requirements.json'
                if not path.exists():write_json(path,frozen)
                if not (folder/'requirements_manifest.json').exists():manifest(folder/'requirements_manifest.json',[path,folder/'requirements_stage1.json',folder/'stage1/result.json'],phase='stage1_requirements_frozen_before_stage2')
                verify(folder/'requirements_manifest.json')
                original=read(folder/'historical_input.json');catalog=read(folder/'evidence_catalog.json')
                p2={'schema_version':'phase32.context.v1',**{k:original[k] for k in ['question','document','coverage','chunks']},
                    'requirements':frozen['requirements'],'evidence_catalog':catalog}
                schema=grounding_schema([r['requirement_id'] for r in frozen['requirements']],
                    [c['chunk_id'] for c in original['chunks']],[e['evidence_id'] for e in catalog['units']])
                r2=runner.stage(folder,'stage2',p2,(ROOT/'generation/prompts/phase32_grounding.txt').read_text(encoding='utf-8'),schema,
                    lambda raw:validator.grounding(raw,frozen,original,catalog))
                if r2['status']=='ok':output=render(r2['validation'],original,catalog)
            else:write_json(folder/'stage2/skipped.json',{'reason':'stage1_not_valid','status':r1['status']})
            stages=[s for s in [r1,r2] if s]
            result={'status':r2['status'] if r2 else 'stage1_'+r1['status'],'public_output':output,
                'stage1_status':r1['status'],'stage2_status':r2['status'] if r2 else 'skipped',
                'stage_seconds_sum':sum(s['stage_seconds'] for s in stages),
                'end_to_end_seconds':time.perf_counter()-start,
                'latency_note':'Historical Top-5 reused without retrieval calls. Total is requirements + grounding + local IO/validation/pacing, excludes prepare/model discovery. On resumption elapsed segment differs; stage_seconds_sum preserves original stages.',
                'tokens_reported':{key:sum(s['tokens_reported'][key] for s in stages) for key in r1['tokens_reported']},
                'attempt_count':sum(s['attempt_count'] for s in stages),'estimated_cost':None}
            write_json(folder/'result.json',result)
            write_json(folder/'public_output.json',output)
    finally:provider.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['prepare','freeze','run'])
    {'prepare':prepare,'freeze':freeze,'run':run}[parser.parse_args().command]()
