"""Offline uniform revalidation and metrics; no provider or retrieval calls."""
import json
import copy
import time
from pathlib import Path
import generation.phase324.evaluation as evaluation
from generation.phase324_rerun.service import BASE,ROOT,read,verify_sources,verify_run
from generation.phase323.renderer import render
from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context
from .requirements import requirements
from .literal_validator import grounding
from .adjacent_context import attach
from .table_headers import attach_headers

def evaluate():
    verify_sources();verify_run();evaluation.BASE=BASE
    cases,attempts=evaluation.collect()
    normalized=[]
    for c in cases:
        start=time.perf_counter();initial=copy.deepcopy(c)
        r1=c['stages']['stage1'];r2=c['stages']['stage2']
        if r1.get('raw_text') and r1.get('finish_reason')=='STOP':
            s1=requirements(r1['raw_text'],c['stage_inputs']['stage1'])
            r1['initial_status']=r1['status'];r1['initial_validation']=r1.get('validation')
            r1['validation']=s1;r1['status']='ok' if s1['valid'] else 'validation_error'
        if r2 and r2.get('raw_text') and r2.get('finish_reason')=='STOP':
            v=grounding(r2['raw_text'],c['requirements_projection'],c['original_input'],c['evidence_catalog'])
            r2['initial_status']=r2['status'];r2['initial_validation']=r2.get('validation')
            r2['validation']=v;r2['status']='ok' if v['valid'] else 'validation_error'
            public=attach(attach_headers(render(v,c['original_input'],c['evidence_catalog'])),c['original_input'],c['evidence_catalog']) if v['valid'] else None
            c.update(status=r2['status'],stage1_status=r1['status'],stage2_status=r2['status'],public_output=public,answerable=public['answerable'] if public else None)
        completion=BASE/'cases'/c['id']/'completion.json'
        if completion.exists():
            c['completion']=read(completion)
            c['end_to_end_seconds']=c['completion']['end_to_end_seconds']
        c['deterministic_postprocess_seconds']=time.perf_counter()-start
        c['end_to_end_seconds']+=c['deterministic_postprocess_seconds']
        c['attempt_count']=sum(s['attempt_count'] for s in c['stages'].values() if s)
        c['tokens_reported']={k:sum(s['tokens_reported'][k] for s in c['stages'].values() if s) for k in r1['tokens_reported']}
        c['initial_pipeline_result']=initial
        normalized.append(c)
    metrics=evaluation.metrics(normalized,attempts)
    technical=[]
    for c in normalized:
        if c['answerable'] is not True:continue
        for claim in c['public_output']['claims']:
            for citation in claim['citations']:
                ref={k:citation[k] for k in ['chunk_id','evidence_id']}
                literal=resolve(ref,c['original_input'],c['evidence_catalog'])
                assert all(citation[k]==v for k,v in literal.items())
                assert citation['citation_context']==context(literal)
                adjacent=citation.get('adjacent_context')
                if adjacent:
                    src=adjacent['source'];rr=resolve({k:src[k] for k in ['chunk_id','evidence_id']},c['original_input'],c['evidence_catalog'])
                    assert all(src[k]==v for k,v in rr.items())
                    assert src['citation_context']==context(rr)
                    assert src['chunk_id']==citation['chunk_id']
                technical.append({'id':c['id'],'claim_id':claim['claim_id'],'chunk_id':citation['chunk_id'],'evidence_id':citation['evidence_id'],'valid':True,'has_adjacent_context':bool(adjacent)})
    output={'schema_version':'phase324.rerun.regression_outputs.v2','regression_only':True,'independent_benchmark':False,
        'model_config':read(ROOT/'config/generation_phase324_rerun.json'),'cases':normalized,'attempts':attempts,
        'metrics':metrics,'technical_citation_checks':technical,'historical_outputs_modified':False,
        'new_retrieval_calls':0,'quality_regenerations':0,'production_approved':False,
        'latency_note':'reconstructed requirements+grounding+pacing+deterministic postprocess; historical Top5; operator delay for first Stage2 completion excluded',
        'adaptation_note':'prompt fixed before new generation; deterministic validators adapted during exposed regression per user authorization, applied uniformly to same raw outputs; all versions and initial results preserved'}
    target=BASE/'regression_outputs.json'
    if target.exists():raise RuntimeError('Final aggregate exists; no overwrite')
    target.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (BASE/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({suite:{k:v for k,v in m.items() if k in ['cases','evaluable_pipelines','matrix_against_B_non_disputed','false_accepts','false_rejects','accepted_answers','abstentions','contract_failures','B_true_contract_failures','calls','retries','tokens']} for suite,m in metrics.items()},ensure_ascii=False,indent=2))
    verify_sources();verify_run()
if __name__=='__main__':evaluate()
