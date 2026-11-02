"""Complete only never-attempted Stage2 after source-exact Stage1 validation."""
import time
from generation.phase324_rerun.service import (BASE,ROOT,read,verify_sources,verify_run,
    GeminiProvider,historical_transport,requirements_schema,resolve,context,grounding_schema)
from generation.phase323.projection import project
from generation.phase323.renderer import render
from retrieval.core import write_json
from .requirements import requirements
from .literal_validator import grounding

def complete():
    verify_sources();verify_run()
    if (BASE/'execution_stop.json').exists():raise RuntimeError('Daily quota stop: no automatic continuation.')
    cfg=read(ROOT/'config/generation_phase324_rerun.json');provider=GeminiProvider(cfg)
    historical_transport.BASE=BASE
    try:
        provider.discover(BASE/'model_availability_completion.json')
        if cfg['model'] not in provider.discovered:raise RuntimeError('Fixed model unavailable')
        runner=historical_transport.StageRunner(provider,cfg)
        for case in read(BASE/'cases.json')['cases']:
            folder=BASE/'cases'/case['id'];r1=read(folder/'stage1/result.json')
            if r1['status']!='validation_error' or (folder/'stage2/result.json').exists():continue
            validation=requirements(r1['raw_text'],read(folder/'stage1/input.json'))
            write_json(folder/'stage1_effective_validation.json',validation)
            if not validation['valid']:continue
            start=time.perf_counter();original=read(folder/'input.json');catalog=read(folder/'evidence_catalog.json')
            frozen=project(validation['output']);write_json(folder/'requirements_projection.json',frozen)
            write_json(folder/'requirements_stage1.json',validation['output'])
            payload={'schema_version':'phase324.context.v1',**{k:original[k] for k in ['question','document','coverage','chunks']},'requirements':frozen['requirements'],'evidence_catalog':catalog}
            contexts=[]
            for unit in catalog['units']:
                structural=context(resolve({k:unit[k] for k in ['chunk_id','evidence_id']},original,catalog))
                contexts.append({'evidence_id':unit['evidence_id'],'status':structural['status'],'parents':[{k:p[k] for k in ['role','text','page','block_id']} for p in structural.get('parents',[])]})
            payload['citation_contexts']=contexts
            schema=grounding_schema([q['requirement_id'] for q in frozen['requirements']],[c['chunk_id'] for c in original['chunks']],[u['evidence_id'] for u in catalog['units']])
            r2=runner.stage(folder,'stage2',payload,(ROOT/'generation/prompts/phase324_rerun_grounding.txt').read_text(encoding='utf-8'),schema,lambda raw:grounding(raw,frozen,original,catalog))
            output=render(r2['validation'],original,catalog) if r2['status']=='ok' else None
            write_json(folder/'completion.json',{'reason':'Stage1 optional annotations deterministically neutralized; first Stage2 call, not regeneration','stage1_original_status':r1['status'],'status':r2['status'],'public_output':output,'completion_seconds':time.perf_counter()-start,'end_to_end_seconds':r1['stage_seconds']+r2['stage_seconds']})
            print('FIRST_STAGE2_COMPLETED',case['id'],r2['status'],flush=True)
    finally:provider.close()
    verify_sources();verify_run()
if __name__=='__main__':complete()
