"""Single-pass, frozen-context regressions. Never performs retrieval."""
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from retrieval.core import ROOT, write_json
from generation.provider import GeminiProvider
from generation.phase323 import requirements
from generation.phase323.projection import project
from generation.phase323.renderer import render
from generation.phase323.evidence_catalog import build
from generation.phase323.contracts import requirements_schema
from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context
from generation.phase323 import service as historical_transport
from .contracts import grounding_schema
from . import validator

BASE=ROOT/'data/phase324_rerun_20261013'


def read(path):return json.loads(path.read_text(encoding='utf8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sources():
    for path,h in read(BASE/'protected_before.json').items():
        if sha(ROOT/path)!=h:raise ValueError('historical_integrity_changed:'+path)


def prepare():
    if (BASE/'cases.json').exists():raise RuntimeError('Already prepared; no overwrite.')
    verify_sources();rows=[]
    for c in read(ROOT/'data/phase323/cases.json')['cases']:
        original=read(ROOT/'data/phase323/cases'/c['id']/'historical_input.json')
        rows.append(dict(id=c['id'],suite='historical27',historical_B=c['historical_B'],
                         gold_disputed=c['gold_disputed'],category=c['category'],original_input=original))
    frozen=read(ROOT/'data/reserved_eval_v1/generation_raw.json')
    for c in frozen['cases']:
        rows.append(dict(id=c['id'],suite='reserved_v1_regression',original_input=c['original_input']))
    assert len(rows)==77
    for c in rows:
        folder=BASE/'cases'/c['id'];write_json(folder/'input.json',c.pop('original_input'))
        write_json(folder/'evidence_catalog.json',build(read(folder/'input.json')))
    write_json(BASE/'cases.json',{'regression_only':True,'cases':rows})


def freeze():
    verify_sources()
    if not read(BASE/'local_tests.json')['all_passed']:raise RuntimeError('Tests must pass before generation.')
    paths=list((ROOT/'generation/phase324_rerun').glob('*.py'))+list((ROOT/'tests_phase324_rerun').glob('*.py'))
    paths += [ROOT/'generation/prompts/phase324_rerun_grounding.txt',ROOT/'config/generation_phase324_rerun.json',
              ROOT/'generation/prompts/phase324_rerun_requirements.txt',BASE/'cases.json',BASE/'local_tests.json',BASE/'protected_before.json',ROOT/'PHASE324_RERUN.md']
    paths += list((BASE/'cases').glob('*/input.json'))+list((BASE/'cases').glob('*/evidence_catalog.json'))
    write_json(BASE/'frozen_manifest.json',{'files':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},
        'timestamp_utc':datetime.now(timezone.utc).isoformat(),'generation_calls':0,'regression_only':True})


def verify_run():
    for path,h in read(BASE/'frozen_manifest.json')['files'].items():
        if sha(ROOT/path)!=h:raise RuntimeError('phase324_frozen_changed:'+path)


def run(suite):
    verify_sources();verify_run()
    cfg=read(ROOT/'config/generation_phase324_rerun.json');provider=GeminiProvider(cfg)
    historical_transport.BASE=BASE # journal destination only; frozen source never edited
    try:
        provider.discover(BASE/('model_availability_'+suite+'.json'))
        if cfg['model'] not in provider.discovered:raise RuntimeError('Fixed model unavailable; no fallback')
        runner=historical_transport.StageRunner(provider,cfg)
        for c in read(BASE/'cases.json')['cases']:
            if c['suite']!=suite:continue
            folder=BASE/'cases'/c['id']
            if (folder/'result.json').exists():continue
            verify_run();start=time.perf_counter()
            original=read(folder/'input.json');catalog=read(folder/'evidence_catalog.json')
            p1=requirements.payload(original['question'])
            r1=runner.stage(folder,'stage1',p1,(ROOT/'generation/prompts/phase324_rerun_requirements.txt').read_text(encoding='utf8'),
                requirements_schema([s['segment_id'] for s in p1['question_segments']]),lambda raw:validator.requirements(raw,p1))
            r2=None;output=None
            if r1['status']=='ok':
                frozen=project(r1['validation']['output']);write_json(folder/'requirements_stage1.json',r1['validation']['output'])
                write_json(folder/'requirements_projection.json',frozen)
                p2={'schema_version':'phase324.context.v1',**{k:original[k] for k in ['question','document','coverage','chunks']},
                    'requirements':frozen['requirements'],'evidence_catalog':catalog}
                contexts=[]
                for unit in catalog['units']:
                    structural=context(resolve({k:unit[k] for k in ['chunk_id','evidence_id']},original,catalog))
                    contexts.append({'evidence_id':unit['evidence_id'],'status':structural['status'],
                        'parents':[{k:p[k] for k in ['role','text','page','block_id']} for p in structural.get('parents',[])]})
                p2['citation_contexts']=contexts
                schema=grounding_schema([r['requirement_id'] for r in frozen['requirements']],
                    [ch['chunk_id'] for ch in original['chunks']],[u['evidence_id'] for u in catalog['units']])
                r2=runner.stage(folder,'stage2',p2,(ROOT/'generation/prompts/phase324_rerun_grounding.txt').read_text(encoding='utf8'),schema,
                    lambda raw:validator.grounding(raw,frozen,original,catalog))
                if r2['status']=='ok':output=render(r2['validation'],original,catalog)
            stages=[s for s in [r1,r2] if s]
            result={'id':c['id'],'suite':suite,'status':r2['status'] if r2 else 'stage1_'+r1['status'],
                'stage1_status':r1['status'],'stage2_status':r2['status'] if r2 else 'skipped','public_output':output,
                'end_to_end_seconds':time.perf_counter()-start,'attempt_count':sum(s['attempt_count'] for s in stages),
                'tokens_reported':{k:sum(s['tokens_reported'][k] for s in stages) for k in r1['tokens_reported']}}
            write_json(folder/'result.json',result)
            errors=[e for st in stages for e in st.get('api_errors',[])]
            if any('GenerateRequestsPerDay' in e.get('message','') or 'requests per day' in e.get('message','').lower() for e in errors):
                write_json(BASE/'execution_stop.json',{'reason':'daily_quota','case_id':c['id'],'automatic_continuation':False})
                print('DAILY_QUOTA_STOP',c['id'],flush=True);break
            print('CASE_COMPLETED',c['id'],result['status'],flush=True)
    finally:provider.close()
    verify_sources();verify_run()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['prepare','freeze','run'])
    parser.add_argument('--suite',choices=['historical27','reserved_v1_regression']);args=parser.parse_args()
    if args.command=='run':
        if not args.suite:parser.error('--suite required')
        run(args.suite)
    else:{'prepare':prepare,'freeze':freeze}[args.command]()
