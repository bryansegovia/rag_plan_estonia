"""Controlled K-only Top10 experiment. Reuses frozen rankings and requirements."""
import argparse
import copy
import time
from datetime import datetime, timezone

from experiments.phase43r_technical import ROOT, ORIGINAL, PROMPT, read, sha, verify
from experiments import phase43r_recovery as recovery
from experiments.phase43_top20_e2e import index_snapshot
from generation.phase324_rerun.contracts import grounding_schema
from generation.phase323 import service as transport
from retrieval.core import write_json

BASE=ROOT/'data/phase44_top10_comparison'
COMPARATOR=ROOT/'data/phase43r_top20_recovery'


def prefix_input(original_payload, k=10):
    if k!=10 or len(original_payload['chunks'])!=20:raise ValueError('Expected frozen Top20 to Top10')
    payload=copy.deepcopy(original_payload)
    payload['chunks']=payload['chunks'][:k]
    ids={c['chunk_id'] for c in payload['chunks']}
    if len(ids)!=k:raise ValueError('Duplicate prefix IDs')
    payload['evidence_catalog']['units']=[u for u in payload['evidence_catalog']['units'] if u['chunk_id'] in ids]
    eids={u['evidence_id'] for u in payload['evidence_catalog']['units']}
    payload['citation_contexts']=[u for u in payload['citation_contexts'] if u['evidence_id'] in eids]
    return payload


def verify_run():
    verify(read(BASE/'protected.json'))
    if (BASE/'frozen_manifest.json').exists():verify(read(BASE/'frozen_manifest.json')['files'])


def prepare():
    if BASE.exists():raise RuntimeError('No overwrite')
    m=read(COMPARATOR/'manifest.json')
    protected=dict(read(COMPARATOR/'protected.json'));protected.update(m['artifact_sha256'])
    protected[(COMPARATOR/'manifest.json').relative_to(ROOT).as_posix()]=sha(COMPARATOR/'manifest.json')
    verify(protected)
    ranking={c['id']:c for c in read(ROOT/'data/phase41_retrieval_expansion/retrieval_top50.json')['cases']}
    labels=read(ROOT/'data/phase41_retrieval_expansion/b10_b20_adjudication.json')
    cases=[];adjudications=[]
    for c in labels['cases']:
        cid=c['id'];source=ORIGINAL/'cases'/cid
        payload=prefix_input(read(source/'stage2_payload.json'))
        original=read(source/'input.json');original['chunks']=original['chunks'][:10]
        expected=ranking[cid]['results'][:10]
        assert [u['chunk_id'] for u in payload['chunks']]==[u['chunk_id'] for u in expected]
        assert all(u['text']==r['text'] and u['pages']==r['physical_pages'] and u['chunk_sha256']==r['chunk_sha256'] for u,r in zip(payload['chunks'],expected))
        assert payload['requirements']==read(source/'requirements_projection.json')['requirements']
        ids={u['chunk_id'] for u in payload['chunks']}
        b=copy.deepcopy(c['B10'])
        # Offline frozen witness verification, never observes a new model output.
        for requirement in b['requirements']:
            assert set(requirement.get('supporting_topK_chunk_ids',[]))<=ids
            for witness in requirement.get('literal_support',[])+requirement.get('review_context_not_positive_evidence',[]):
                row=next(r for r in expected if r['chunk_id']==witness['chunk_id'])
                assert row['text'][witness['start']:witness['end']]==witness['quote']
                assert row['rank']==witness['rank']
        assert b['value']==all(r['status']=='supported' for r in b['requirements'])
        folder=BASE/'cases'/cid
        requirements=read(source/'requirements_projection.json')
        schema=grounding_schema([r['requirement_id'] for r in requirements['requirements']],
            [u['chunk_id'] for u in payload['chunks']],[u['evidence_id'] for u in payload['evidence_catalog']['units']])
        for name,value in [('input.json',original),('stage2_payload.json',payload),('requirements_projection.json',requirements),
            ('evidence_catalog.json',payload['evidence_catalog']),('full_contract.json',schema),('frozen_ranking.json',expected)]:write_json(folder/name,value)
        cases.append({'id':cid,'question':c['question'],'category':c['category'],'A':c['A_frozen'],
            'B5':c['B5_frozen'],'B10':b['value'],'B20':c['B20']['value']})
        adjudications.append({'id':cid,'B10':b,'basis':'Frozen Phase41 offline semantic adjudication; exact prefix/text/offsets verified before Phase44 generation',
            'model_outputs_used':False})
    assert len(cases)==50 and sum(c['A'] for c in cases)==33 and sum(c['B10'] for c in cases)==30
    write_json(BASE/'protected.json',protected)
    write_json(BASE/'cases.json',{'dataset_role':'DEVELOPMENT / REGRESSION SET','cases':cases})
    write_json(BASE/'b10_adjudication.json',{'definition':labels.get('method'),'source':'data/phase41_retrieval_expansion/b10_b20_adjudication.json',
        'source_sha256':sha(ROOT/'data/phase41_retrieval_expansion/b10_b20_adjudication.json'),'generation_calls':0,'cases':adjudications})
    snap=index_snapshot()
    if snap!=m['index_after']:raise RuntimeError('Index changed')
    write_json(BASE/'index_before.json',snap)
    write_json(BASE/'protocol.json',{'created_at_utc':datetime.now(timezone.utc).isoformat(),'only_variable':'original Dense Top20 -> original prefix Top10',
        'stage1_calls':0,'retrieval_calls':0,'quality_regenerations':0,'configuration_source':'data/phase43_top20_e2e/config.json',
        'transport':'exact Phase43R PacedProvider, wire-schema ID delegation and local exact validation',
        'mandatory_gates':{'retrieval_coverage_min':.90,'FA_max':0,'unsupported_max':0,'incorrect_max':0,'invalid_public_citations_max':0,'partial_leakage_max':0,
            'answer_correctness_min':.95,'claim_correctness_min':.95,'decomposition_min':.98,'completion_min':.98},
        'selection_policy_before_generation':{'small_loss':'At most one previously correct Top20 answer lost AND no more than one fewer TA overall',
            'significant_saving':'At least 30% reduction in total reported prompt tokens, with improvement in Stage2 mean latency or completed API mean latency',
            'recommend_top10':'All mandatory gates AND small_loss AND significant_saving',
            'recommend_top20':'Complete comparison but Top10 fails safety/quality gates or loses too many correct answers',
            'inconclusive':'Incomplete technical comparison or cost/quality tradeoff does not meet predeclared policy without a clear superior strategy'},
        'comparability_limitations':['Same model ID and SDK; backend version and inference nondeterminism cannot be isolated in a single run.',
            'Top20 comparator reuses six original Phase43 completions with remote ID enums; additionally report the homogeneous 44 pairs that used Phase43R transport.',
            'Pacing included in Stage2 wall latency; compare actual API latency separately. No monetary prices assumed.']})
    print('PREPARED 50; B10=30/33; offline gold frozen before calls',flush=True)


def freeze():
    verify_run()
    if not read(BASE/'local_tests.json')['all_passed']:raise RuntimeError('Tests not passed')
    paths=[p for p in BASE.rglob('*') if p.is_file()]+[ROOT/'experiments/phase44_top10.py']+list((ROOT/'tests_phase44').glob('*.py'))
    write_json(BASE/'frozen_manifest.json',{'files':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},'generation_calls':0,
        'created_at_utc':datetime.now(timezone.utc).isoformat(),'semantic_configuration_unchanged':True})


def run():
    verify_run();cfg=read(ORIGINAL/'config.json')
    # Journal/pacing destinations only. Frozen source code/configuration unchanged.
    recovery.BASE=BASE;transport.BASE=BASE
    provider=recovery.PacedProvider(cfg)
    try:
        provider.discover(BASE/('model_availability_'+str(time.time_ns())+'.json'))
        if cfg['model'] not in provider.discovered:raise RuntimeError('Fixed model unavailable, no fallback')
        runner=transport.StageRunner(provider,cfg)
        for c in read(BASE/'cases.json')['cases']:
            folder=BASE/'cases'/c['id']
            if (folder/'result.json').exists():continue
            verify(read(BASE/'frozen_manifest.json')['files'])
            start=time.perf_counter();original=read(folder/'input.json');catalog=read(folder/'evidence_catalog.json')
            requirements=read(folder/'requirements_projection.json');schema=read(folder/'full_contract.json')
            provider.folder=folder
            stage=runner.stage(folder,'stage2',read(folder/'stage2_payload.json'),PROMPT.read_text(encoding='utf8'),schema,
                lambda raw:recovery.validate(raw,schema,requirements,original,catalog))
            output=recovery.public(stage['validation'],original,catalog) if stage['status']=='ok' else None
            write_json(folder/'result.json',{**c,'status':stage['status'],'public_output':output,'stage1_calls':0,
                'stage2':stage,'end_to_end_seconds':time.perf_counter()-start})
            if stage['status']=='technical_error':
                write_json(BASE/'execution_stop.json',{'case_id':c['id'],'reason':'technical_error','errors':stage.get('api_errors'),
                    'progress_preserved':True,'automatic_replay':False});break
    finally:provider.close()
    verify_run();after=index_snapshot();write_json(BASE/'index_after.json',after)
    if after!=read(BASE/'index_before.json'):raise RuntimeError('Index changed')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['prepare','freeze','run']);args=p.parse_args()
    {'prepare':prepare,'freeze':freeze,'run':run}[args.command]()
