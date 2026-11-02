"""Isolated Top20 development regression; frozen Stage1, no retrieval calls."""
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone

from retrieval.core import ROOT, digest, write_json
from generation.phase323 import service as transport
from generation.phase323.evidence_catalog import build, resolve
from generation.phase321.citation_context import context
from generation.phase324_rerun.contracts import grounding_schema
from generation.phase324_presentation.literal_validator import grounding
from generation.phase323.renderer import render
from generation.phase324_presentation.table_headers import attach_headers
from generation.phase324_presentation.adjacent_context import attach
from generation.provider import GeminiProvider

BASE = ROOT/'data/phase43_top20_e2e'
OLD = ROOT/'data/phase324_rerun_20261013'
PROMPT = ROOT/'generation/prompts/phase324_rerun_grounding.txt'


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(files):
    changed = [p for p,h in files.items() if not (ROOT/p).is_file() or sha(ROOT/p)!=h]
    if changed:
        raise RuntimeError('Integrity changed: '+repr(changed))


def index_snapshot():
    from qdrant_client import QdrantClient
    cfg=read(ROOT/'config/retrieval.json')
    client=QdrantClient(url=cfg['url'])
    try:
        points=[]; offset=None
        while True:
            batch,offset=client.scroll(cfg['collection'],limit=256,offset=offset,with_payload=True,with_vectors=True)
            points.extend({'id':str(p.id),'payload':p.payload,'vector':p.vector} for p in batch)
            if offset is None:break
        points.sort(key=lambda p:p['id'])
        return {'count':len(points),'vectors_and_payload_sha256':digest(points),
                'collection_config':client.get_collection(cfg['collection']).config.model_dump(mode='json')}
    finally:
        client.close()


def top20_input(original, ranked):
    if len(ranked)<20 or [r['rank'] for r in ranked[:20]]!=list(range(1,21)):
        raise ValueError('Invalid frozen ranking')
    chunks=[]
    for row in ranked[:20]:
        if not row['relational_eligible'] or hashlib.sha256(row['text'].encode()).hexdigest()!=row['text_sha256']:
            raise ValueError('Ineligible or changed frozen text')
        chunks.append({**{k:row[k] for k in ['chunk_id','chunk_sha256','text','section','subsection','program','relational_eligible','warnings','coverage_limitations']},'pages':row['physical_pages']})
    if len({c['chunk_id'] for c in chunks})!=20:raise ValueError('Duplicate chunk')
    return {**original,'chunks':chunks}


def catalog20(original):
    # The historical builder accepts exactly five chunks. Apply it unchanged
    # to four consecutive groups; locators depend only on source hash/offsets.
    # This is context transport, not evidence selection or a new locator rule.
    if len(original['chunks'])!=20:raise ValueError('Expected twenty chunks')
    catalogs=[build({**original,'chunks':original['chunks'][i:i+5]}) for i in range(0,20,5)]
    return {**catalogs[0],'units':[u for cat in catalogs for u in cat['units']]}


def prepare():
    if BASE.exists():raise RuntimeError('No overwrite')
    historical=read(ROOT/'data/phase42_query_expansion/retrieval_results.json')
    protected=dict(historical['protected_historical_sha256_before_after'])
    m42=ROOT/'data/phase42_query_expansion/manifest.json'
    protected.update(read(m42)['artifact_sha256']);protected[m42.relative_to(ROOT).as_posix()]=sha(m42)
    protected.update({p:v['sha256'] for p,v in read(m42)['verified_frozen_manifests'].items()})
    verify(protected)
    ranked=read(ROOT/'data/phase41_retrieval_expansion/retrieval_top50.json')['cases']
    expanded={c['id']:c for c in historical['cases']}
    labels={c['id']:c for c in read(ROOT/'data/phase41_retrieval_expansion/b10_b20_adjudication.json')['cases']}
    snapshot=index_snapshot()
    if snapshot['vectors_and_payload_sha256']!='a843059c6f5490b3e93be4e65c2039e5e2cdb1869c3b0493ee252825219c91f6':raise ValueError('Index changed')
    rows=[]
    for case in ranked:
        cid=case['id'];folder=BASE/'cases'/cid
        assert case['results'][:20]==expanded[cid]['original_top20']
        source=OLD/'cases'/cid
        original=top20_input(read(source/'input.json'),case['results'])
        frozen=read(source/'requirements_projection.json')
        catalog=catalog20(original)
        contexts=[]
        for unit in catalog['units']:
            structural=context(resolve({k:unit[k] for k in ['chunk_id','evidence_id']},original,catalog))
            contexts.append({'evidence_id':unit['evidence_id'],'status':structural['status'],
                'parents':[{k:p[k] for k in ['role','text','page','block_id']} for p in structural.get('parents',[])]})
        payload={'schema_version':'phase324.context.v1',**{k:original[k] for k in ['question','document','coverage','chunks']},
                 'requirements':frozen['requirements'],'evidence_catalog':catalog,'citation_contexts':contexts}
        for filename,value in [('input.json',original),('frozen_ranking.json',case['results'][:20]),
            ('requirements_projection.json',frozen),('stage1_historical.json',read(source/'stage1/result.json')),
            ('evidence_catalog.json',catalog),('stage2_payload.json',payload)]:write_json(folder/filename,value)
        assert sha(source/'requirements_projection.json')==sha(folder/'requirements_projection.json')
        rows.append({'id':cid,'category':case['category'],'question':original['question'],
            'A':labels[cid]['A_frozen'],'B20':labels[cid]['B20']['value'],
            'stage1_source':(source/'requirements_projection.json').relative_to(ROOT).as_posix(),
            'stage1_sha256':sha(source/'requirements_projection.json')})
    assert len(rows)==50 and sum(c['B20'] for c in rows)==32
    write_json(BASE/'cases.json',{'dataset_role':'DEVELOPMENT / REGRESSION SET','cases':rows})
    write_json(BASE/'protected_before.json',protected)
    write_json(BASE/'index_before.json',snapshot)
    write_json(BASE/'config.json',read(ROOT/'config/generation_phase324_rerun.json'))
    print('PREPARED 50; Stage1 calls=0; original frozen Top20 verified',flush=True)


def freeze():
    verify(read(BASE/'protected_before.json'))
    tests=read(BASE/'local_tests.json')
    if not tests['all_passed']:raise ValueError('Tests not passed')
    paths=[p for p in BASE.rglob('*') if p.is_file()]
    paths += [ROOT/'experiments/phase43_top20_e2e.py']+list((ROOT/'tests_phase43').glob('*.py'))
    write_json(BASE/'frozen_manifest.json',{'files':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},
        'timestamp_utc':datetime.now(timezone.utc).isoformat(),'stage1_calls':0,'generation_calls':0,
        'only_experimental_change':'original Dense Top20 context instead of historical Top5'})


def run():
    verify(read(BASE/'protected_before.json'));verify(read(BASE/'frozen_manifest.json')['files'])
    cfg=read(BASE/'config.json');provider=GeminiProvider(cfg)
    transport.BASE=BASE
    try:
        provider.discover(BASE/'model_availability.json')
        if cfg['model'] not in provider.discovered:raise RuntimeError('Fixed model unavailable; no fallback')
        runner=transport.StageRunner(provider,cfg)
        for c in read(BASE/'cases.json')['cases']:
            folder=BASE/'cases'/c['id']
            if (folder/'result.json').exists():continue
            verify(read(BASE/'frozen_manifest.json')['files'])
            start=time.perf_counter();original=read(folder/'input.json');catalog=read(folder/'evidence_catalog.json')
            frozen=read(folder/'requirements_projection.json');payload=read(folder/'stage2_payload.json')
            schema=grounding_schema([r['requirement_id'] for r in frozen['requirements']],
                [ch['chunk_id'] for ch in original['chunks']],[u['evidence_id'] for u in catalog['units']])
            stage=runner.stage(folder,'stage2',payload,PROMPT.read_text(encoding='utf8'),schema,
                lambda raw:grounding(raw,frozen,original,catalog))
            public=attach(attach_headers(render(stage['validation'],original,catalog)),original,catalog) if stage['status']=='ok' else None
            write_json(folder/'result.json',{**c,'status':stage['status'],'public_output':public,
                'stage1_calls':0,'stage2':stage,'end_to_end_seconds':time.perf_counter()-start})
            if any('GenerateRequestsPerDay' in e.get('message','') or 'requests per day' in e.get('message','').lower() for e in stage.get('api_errors',[])):
                write_json(BASE/'execution_stop.json',{'reason':'daily_quota','case_id':c['id']});break
    finally:provider.close()
    verify(read(BASE/'protected_before.json'));verify(read(BASE/'frozen_manifest.json')['files'])
    after=index_snapshot();write_json(BASE/'index_after.json',after)
    if after!=read(BASE/'index_before.json'):raise RuntimeError('Index changed')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['prepare','freeze','run']);args=p.parse_args()
    {'prepare':prepare,'freeze':freeze,'run':run}[args.command]()
