"""Reserved v2 one-pass E2E. Frozen pipeline imports, isolated journals only.

Generation never reads gold, B20, category, expected answers or review notes.
Those files are accessed by preflight integrity checks and later evaluation only.
"""
import argparse
import json
import hashlib
import time
from datetime import datetime,timezone
from pathlib import Path

from retrieval.core import write_json
from experiments.phase43_top20_e2e import catalog20,index_snapshot
from experiments import phase43r_recovery as recovery
from generation.phase323 import service as transport
from generation.phase323.requirements import payload as question_payload
from generation.phase323.contracts import requirements_schema
from generation.phase323.projection import project
from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context
from generation.phase324_presentation.requirements import requirements as validate_requirements
from generation.phase324_rerun.contracts import grounding_schema
from generation.contracts import parse_wire

ROOT=Path(__file__).resolve().parents[1];DATA=ROOT/'data/reserved_eval_v2'
BASE=DATA/'freeze3'
P1=ROOT/'generation/prompts/phase324_rerun_requirements.txt'
P2=ROOT/'generation/prompts/phase324_rerun_grounding.txt'
CONFIG=ROOT/'config/generation_phase324_rerun.json'

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(files):
    bad=[p for p,h in files.items() if sha(ROOT/p)!=h]
    if bad:raise RuntimeError('Protected changes; STOP: '+repr(bad))

def guard():
    verify(read(BASE/'protected.json'))
    if (BASE/'prepared_manifest.json').exists():verify(read(BASE/'prepared_manifest.json')['files'])

def prepare():
    if BASE.exists():raise RuntimeError('Already prepared; no overwrite.')
    m1=read(DATA/'dataset_manifest.json');m2=read(DATA/'freeze2_manifest.json')
    protected=read(DATA/'historical_snapshot.json')
    protected.update(m1['files']);protected.update(m1['protected_source_sha256'])
    protected.update(m2['files']);protected.update(read(DATA/'candidate_pipeline_manifest.json')['source_sha256'])
    for p in [DATA/'dataset_manifest.json',DATA/'freeze2_manifest.json',ROOT/'RESERVED_EVAL_V2.md']:
        protected[p.relative_to(ROOT).as_posix()]=sha(p)
    verify(protected)
    # Labels are used ONLY to verify preflight counts, never persisted to inputs.
    a=read(DATA/'a_labels.json');b=read(DATA/'b20_adjudication.json')['cases']
    matrix={(aa,bb):sum(c['A_frozen']==aa and c['B20']==bb for c in b) for aa in [True,False] for bb in [True,False]}
    assert len(a)==50 and sum(a.values())==33 and matrix=={(True,True):31,(True,False):2,(False,True):0,(False,False):17}
    before=index_snapshot()
    assert before==read(DATA/'freeze2_index_after.json')
    write_json(BASE/'protected.json',protected);write_json(BASE/'index_before.json',before)
    top=read(DATA/'retrieval_top20.json')['cases']
    template=read(ROOT/'data/phase43_top20_e2e/cases/rev1-direct-01/input.json')
    cases=[]
    for c in top:
        original={'schema_version':'phase3.v1','question':c['question'],
            'document':template['document'],'coverage':template['coverage'],'chunks':[]}
        for r in c['results']:
            m=r['metadata']
            original['chunks'].append({**{k:m[k] for k in ['chunk_sha256','text','section','subsection','program','relational_eligible','warnings','coverage_limitations']},
                'chunk_id':r['chunk_id'],'pages':r['physical_pages']})
        catalog=catalog20(original)
        contexts=[]
        for unit in catalog['units']:
            structural=context(resolve({k:unit[k] for k in ['chunk_id','evidence_id']},original,catalog))
            contexts.append({'evidence_id':unit['evidence_id'],'status':structural['status'],
                'parents':[{k:p[k] for k in ['role','text','page','block_id']} for p in structural.get('parents',[])]})
        folder=BASE/'cases'/c['question_id']
        for name,value in [('input.json',original),('evidence_catalog.json',catalog),('citation_contexts.json',contexts),
            ('stage1_payload.json',question_payload(c['question']))]:write_json(folder/name,value)
        cases.append({'id':c['question_id']}) # no category or gold fields in execution list
    write_json(BASE/'cases.json',{'cases':cases})
    write_json(BASE/'protocol.json',{'created_at_utc':datetime.now(timezone.utc).isoformat(),
        'dataset_role':'INDEPENDENT_BENCHMARK','production_approved':False,
        'config_reference':CONFIG.relative_to(ROOT).as_posix(),'config_sha256':sha(CONFIG),
        'stage1_prompt_sha256':sha(P1),'stage2_prompt_sha256':sha(P2),
        'Stage1_validator':'generation.phase324_presentation.requirements.requirements (frozen effective optional-attribute normalization)',
        'Stage2_validator':'experiments.phase43r_recovery.validate; exact local identifier enum membership then frozen literal_validator.grounding',
        'renderer':'experiments.phase43r_recovery.public; frozen renderer/table_headers/adjacent_context',
        'transport':'unmodified Phase43R PacedProvider and StageRunner; redirect journal globals only',
        'stage_transport_paths':'<case>/<stage>_transport/stage2; legacy fixed stage2 suffix retained for byte-identical provider code, separated by parent stage',
        'retry_policy':'frozen retry_delay: 429/503 only; no broadened timeout/500 retries; no quality retries',
        'gates_reference':'data/reserved_eval_v2/gates.json','evaluation_only_after_outputs_frozen':True,
        'retrieval_calls':0,'qdrant_search_calls':0,'gold_never_sent':True,'initial_calls_max':100})
    write_json(BASE/'preflight.json',{'protected_files_verified':len(protected),'freeze1_unchanged':True,'freeze2_unchanged':True,
        'questions':50,'A_true':33,'A_false':17,'A_true_B20_true':31,'A_true_B20_false':2,'A_false_B20_true':0,'A_false_B20_false':17,
        'index_verified':True,'model_config':read(CONFIG),'generation_calls':0})
    paths=[p for p in BASE.rglob('*') if p.is_file()]
    paths.append(Path(__file__))
    write_json(BASE/'prepared_manifest.json',{'files':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},
        'frozen_before_generation':True,'generation_calls':0})
    print('PREPARED 50; all protected hashes and index match; no generation yet',flush=True)

def parsed_artifact(stage,target):
    if stage.get('raw_text') is not None:
        try:write_json(target,{'parsed':parse_wire(stage['raw_text']),'parse_error':None})
        except (ValueError,TypeError) as exc:write_json(target,{'parsed':None,'parse_error':str(exc)})

def run():
    guard()
    if (BASE/'outputs_manifest.json').exists():raise RuntimeError('Outputs frozen; no replay.')
    cfg=read(CONFIG)
    recovery.BASE=BASE;transport.BASE=BASE # output locations only
    provider=recovery.PacedProvider(cfg)
    try:
        provider.discover(BASE/'model_availability.json')
        if cfg['model'] not in provider.discovered:raise RuntimeError('Frozen model unavailable; no fallback/model change.')
        runner=transport.StageRunner(provider,cfg)
        for c in read(BASE/'cases.json')['cases']:
            folder=BASE/'cases'/c['id']
            if (folder/'result.json').exists():continue
            guard();start=time.perf_counter()
            original=read(folder/'input.json');catalog=read(folder/'evidence_catalog.json')
            p1=read(folder/'stage1_payload.json')
            provider.folder=folder/'stage1_transport'
            r1=runner.stage(folder,'stage1',p1,P1.read_text(encoding='utf-8'),
                requirements_schema([s['segment_id'] for s in p1['question_segments']]),lambda raw:validate_requirements(raw,p1))
            parsed_artifact(r1,folder/'stage1_parsed.json')
            r2=None;public=None
            if r1['status']=='ok':
                normalized=r1['validation']['output'];projection=project(normalized)
                write_json(folder/'requirements_stage1.json',normalized)
                write_json(folder/'requirements_projection.json',projection)
                payload={'schema_version':'phase324.context.v1',**{k:original[k] for k in ['question','document','coverage','chunks']},
                    'requirements':projection['requirements'],'evidence_catalog':catalog,
                    'citation_contexts':read(folder/'citation_contexts.json')}
                schema=grounding_schema([r['requirement_id'] for r in projection['requirements']],
                    [ch['chunk_id'] for ch in original['chunks']],[u['evidence_id'] for u in catalog['units']])
                provider.folder=folder/'stage2_transport'
                r2=runner.stage(folder,'stage2',payload,P2.read_text(encoding='utf-8'),schema,
                    lambda raw:recovery.validate(raw,schema,projection,original,catalog))
                parsed_artifact(r2,folder/'stage2_parsed.json')
                if r2['status']=='ok':public=recovery.public(r2['validation'],original,catalog)
            else:write_json(folder/'stage2/skipped.json',{'reason':'Stage1 not valid','status':r1['status']})
            stages=[s for s in [r1,r2] if s]
            result={'id':c['id'],'status':r2['status'] if r2 else 'stage1_'+r1['status'],
                'stage1_status':r1['status'],'stage2_status':r2['status'] if r2 else 'skipped',
                'public_output':public,'stage1':r1,'stage2':r2,
                'end_to_end_seconds':time.perf_counter()-start,'stage_seconds_sum':sum(s['stage_seconds'] for s in stages),
                'tokens_reported':{k:sum(s['tokens_reported'][k] for s in stages) for k in r1['tokens_reported']},
                'attempt_count':sum(s['attempt_count'] for s in stages),'estimated_cost':None,
                'retrieval_calls':0,'quality_regenerations':0}
            write_json(folder/'result.json',result);write_json(folder/'public_output.json',public)
            print('CASE FINISHED',c['id'],result['status'],flush=True)
            if any(s['status']=='technical_error' for s in stages):
                write_json(BASE/'execution_stop.json',{'id':c['id'],'reason':'technical_error; frozen retries exhausted or not permitted',
                    'errors':[e for s in stages for e in s.get('api_errors',[])],'progress_preserved':True,'automatic_replay':False})
                break
    except Exception as exc:
        # Provider discovery/operational stop only; no prompts or inputs changed.
        from generation.provider import safe_error
        write_json(BASE/'execution_stop.json',{'reason':'operational_stop','error':safe_error(exc,provider._key),
            'automatic_replay':False,'progress_preserved':True})
        print('OPERATIONAL_STOP (see redacted execution_stop.json)',flush=True)
    finally:provider.close()
    guard();after=index_snapshot();write_json(BASE/'index_after.json',after)
    assert after==read(BASE/'index_before.json')
    rows=[read(p) for p in sorted((BASE/'cases').glob('*/result.json'))]
    write_json(DATA/'freeze3_results.json',{'dataset_role':'INDEPENDENT_BENCHMARK','production_approved':False,
        'evaluation_not_performed_yet':True,'cases':rows,'scheduled':50,'finished':len(rows)})
    paths=[p for p in BASE.rglob('*') if p.is_file()]
    paths.append(DATA/'freeze3_results.json')
    write_json(BASE/'outputs_manifest.json',{'frozen_at_utc':datetime.now(timezone.utc).isoformat(),
        'files':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},'evaluation_started':False,
        'generation_complete_or_technically_stopped':True,'no_quality_replay':True})
    print('OUTPUTS FROZEN; ready for post-hoc evaluation only',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','run']);a=p.parse_args()
    {'prepare':prepare,'run':run}[a.action]()
