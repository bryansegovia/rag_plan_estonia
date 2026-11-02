"""Staged, auditable phase 3.1. No gold labels enter generate_once."""
import argparse
import hashlib
import json
import random
import time
from datetime import datetime, timezone

from retrieval.core import ROOT, load_config, load_chunks, write_json
from .smoke import generation_config, sha
from .provider import GeminiProvider
from .service import make_payload, generate_once
from .table_citations import validate_with_context
from .transport import retry_delay

BASE = ROOT / 'data/phase31'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def manifest(path, files, **metadata):
    if path.exists():
        raise RuntimeError('Refuse overwriting frozen manifest: ' + path.name)
    write_json(path, dict(metadata, frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        files={str(p.relative_to(ROOT)).replace('\\', '/'): sha(p) for p in sorted(set(files))}))


def verify(path):
    for name, expected in read(path)['files'].items():
        if sha(ROOT/name) != expected:
            raise ValueError('Frozen file changed: ' + name)


def freeze_a():
    qs = read(BASE/'evaluation_questions.json')['questions']
    labels = read(BASE/'evaluation_labels_a.json')['labels']
    assert len(qs) == 100 and len(labels) == 100
    from collections import Counter
    assert set(Counter(q['category'] for q in qs).values()) == {10}
    manifest(BASE/'questions_a_manifest.json', [BASE/'evaluation_questions.json', BASE/'evaluation_labels_a.json',
        ROOT/'scripts/build_phase31_dataset.py'], phase='questions_and_A_before_retrieval', generation_calls=0)


def retrieve():
    from retrieval.search import SearchEngine
    from retrieval.store import QdrantStore
    from retrieval.embeddings import LocalEmbedder
    verify(BASE/'questions_a_manifest.json')
    if (BASE/'retrieval_manifest.json').exists():
        raise RuntimeError('Retrieval already frozen.')
    cfg = load_config()
    store = QdrantStore(cfg)
    try:
        engine = SearchEngine(cfg, store, LocalEmbedder(cfg))
        for q in read(BASE/'evaluation_questions.json')['questions']:
            folder = BASE/'cases'/q['id']
            if (folder/'input.json').exists():
                raise RuntimeError('Partial retrieval exists; inspect before resuming, do not overwrite.')
            start = datetime.now(timezone.utc).isoformat()
            result = engine.search(q['question'], top_k=5)
            write_json(folder/'retrieval.json', dict(result, started_at_utc=start))
            write_json(folder/'input.json', make_payload(q['question'], result, engine.chunks))
            print('RETRIEVED', q['id'], flush=True)
    finally:
        store.client.close()
    manifest(BASE/'retrieval_manifest.json', list((BASE/'cases').glob('*/input.json')) + list((BASE/'cases').glob('*/retrieval.json')),
        phase='actual_top5_before_B_annotation_and_generation', generation_calls=0)


def propose_b():
    verify(BASE/'retrieval_manifest.json')
    labels = read(BASE/'evaluation_labels_a.json')['labels']
    proposed = {}
    for q in read(BASE/'evaluation_questions.json')['questions']:
        payload = read(BASE/'cases'/q['id']/'input.json')
        label = labels[q['id']]
        supporting = [[c['chunk_id'] for c in payload['chunks'] if all(s in c['text'] for s in p['required_spans'])]
                      for p in label['parts']]
        sufficient = label['corpus_sufficient'] and bool(supporting) and all(supporting)
        proposed[q['id']] = dict(label, top5_sufficient=bool(sufficient), supporting_ids_per_part=supporting,
            B_annotation='Literal reference spans checked in actual Top-5; retrieval misses require manual equivalent-support review before freeze.')
    write_json(BASE/'evaluation_labels.json', {'labels': proposed, 'review_status': 'pending_manual_review'})
    print('RETRIEVAL_MISSES', [k for k,v in proposed.items() if v['corpus_sufficient'] and not v['top5_sufficient']])


def freeze():
    verify(BASE/'questions_a_manifest.json')
    verify(BASE/'retrieval_manifest.json')
    if read(BASE/'evaluation_labels.json')['review_status'] != 'reviewed_before_generation':
        raise ValueError('Manual B review required before freeze.')
    provider = GeminiProvider(generation_config())
    try:
        provider.discover(BASE/'model_availability/before_generation.json')
        model = read(ROOT/'config/evaluation_phase31.json')['model']
        if model not in provider.discovered:
            raise ValueError('Fixed Gemini model not available; no substitution or OpenAI fallback.')
    finally:
        provider.close()
    files = [ROOT/'config/evaluation_phase31.json', ROOT/'config/generation.json', ROOT/'config/retrieval.json',
        ROOT/'generation/system_prompt.txt', ROOT/'data/chunks.jsonl', ROOT/'data/pages.jsonl',
        BASE/'evaluation_labels.json', BASE/'questions_a_manifest.json', BASE/'retrieval_manifest.json',
        BASE/'annotation_review.json']
    files += list((ROOT/'generation').glob('*.py')) + list((ROOT/'retrieval').glob('*.py'))
    files += list((ROOT/'tests_phase31').glob('*.py'))
    manifest(BASE/'frozen_manifest.json', files, phase='final_configuration_labels_top5_code_before_generation',
        generation_calls=0, model=model, max_output_tokens=generation_config()['max_output_tokens'], fallback=False)


def regression():
    from .retry_quota import effective_folder
    oldbase = ROOT/'data/phase3'
    active = ROOT/read(oldbase/'active_run.json')['output_base']
    results = []
    for q in read(oldbase/'smoke_questions.json')['questions']:
        payload = read(oldbase/'cases'/q['id']/'input.json')
        old = read(effective_folder(active/'cases'/q['id'])/'result.json')
        validation = validate_with_context(old['raw_text'], payload)
        results.append({'id':q['id'], 'original_answerable':old['validation']['output']['answerable'],
            'validation':validation, 'decision_unchanged':validation['output'] is not None and validation['output']['answerable']==old['validation']['output']['answerable'],
            'quote_unchanged': all(a['quote']==b['quote'] for x,y in zip(old['validation']['output']['claims'],(validation['output'] or {}).get('claims',[])) for a,b in zip(x['citations'],y['citations']))})
    write_json(BASE/'regression_results.json', {'cases':results,'generation_calls':0,'all_passed':all(r['validation']['valid'] and r['decision_unchanged'] and r['quote_unchanged'] for r in results)})


def run():
    verify(BASE/'frozen_manifest.json')
    cfg = read(ROOT/'config/evaluation_phase31.json')
    qs = read(BASE/'evaluation_questions.json')['questions']
    assert len(qs)==100 and cfg['repetitions']==1 and not cfg['fallback']
    # Deliberately do not read labels in this function or pass them to the provider.
    provider = GeminiProvider(generation_config())
    rng = random.Random(3101)
    previous_request = 0.0
    try:
        inventory = BASE/'model_availability'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'.json')
        provider.discover(inventory)
        if cfg['model'] not in provider.discovered:
            raise ValueError('Fixed model not listed; generation stopped.')
        for q in qs:
            folder = BASE/'cases'/q['id']
            if (folder/'result.json').exists():
                print('SKIP_COMPLETED_CASE',q['id'],flush=True)
                continue
            verify(BASE/'frozen_manifest.json')
            verify(BASE/'questions_a_manifest.json')
            verify(BASE/'retrieval_manifest.json')
            if list((folder/'attempts').glob('*/reservation.json')):
                raise RuntimeError('Interrupted case has reservations; manual transport audit needed. No blind retry.')
            start = time.perf_counter()
            payload = read(folder/'input.json')
            result = None
            for attempt in range(1,cfg['max_attempts_per_case']+1):
                if len(list((BASE/'cases').glob('*/attempts/*/reservation.json'))) >= cfg['global_attempt_limit']:
                    for rest in qs:
                        target=BASE/'cases'/rest['id']/'result.json'
                        if not target.exists():write_json(target,{'status':'technical_error','reason':'global_attempt_limit','provider':'gemini','model':cfg['model'],'attempt_count':len(list((target.parent/'attempts').glob('*/reservation.json')))})
                    print('STOP_GLOBAL_ATTEMPT_LIMIT',flush=True)
                    return
                wait = max(0,cfg['minimum_request_interval_seconds']-(time.perf_counter()-previous_request))
                if wait: time.sleep(wait)
                af = folder/'attempts'/f'{attempt:02}'
                af.mkdir(parents=True,exist_ok=True)
                with (af/'reservation.json').open('x',encoding='utf-8') as f:
                    json.dump({'model':cfg['model'],'provider':'gemini','started_at_utc':datetime.now(timezone.utc).isoformat(),
                        'input_sha256':sha(folder/'input.json'),'prompt_sha256':sha(ROOT/'generation/system_prompt.txt'),'http_attempts':1},f)
                previous_request = time.perf_counter()
                result = generate_once(provider,cfg['model'],payload)
                write_json(af/'result.json',result)
                if result['status'] != 'api_error':
                    # A completed generation is terminal regardless of correctness or schema validity.
                    if result.get('raw_text') is not None:
                        (af/'raw_text.txt').write_text(result['raw_text'],encoding='utf-8')
                    if result.get('raw_response') is not None: write_json(af/'raw_response.json',result['raw_response'])
                    if result['status'] in ('ok','validation_error'):
                        result['validation'] = validate_with_context(result['raw_text'],payload)
                        result['status'] = 'ok' if result['validation']['valid'] else 'validation_error'
                    break
                delay = retry_delay(result['error'],attempt,cfg)
                if delay is None: break
                delay += rng.uniform(0,cfg['jitter_seconds'])
                write_json(af/'retry.json',{'reason':'availability_only','seconds':delay,'next_attempt':attempt+1})
                print('RETRY',q['id'],result['error'].get('code'),round(delay,2),flush=True)
                time.sleep(delay)
            elapsed = time.perf_counter()-start
            if result['status']=='api_error': result['status']='technical_error'
            result.update(provider='gemini',model=cfg['model'],generation_stage_seconds=elapsed,
                end_to_end_processing_seconds=read(folder/'retrieval.json')['timing']['total_seconds']+elapsed,
                latency_policy='Sum of actual retrieval and generation-stage processing time, including rate waits/retries/validation; preparation annotation wall time and model load excluded. Not a contiguous live request.',
                attempt_count=attempt)
            write_json(folder/'result.json',result)
            if result.get('validation'):write_json(folder/'validated_output.json',result['validation'])
            print('CASE_DONE',q['id'],result['status'],attempt,flush=True)
            if result['status']=='technical_error' and result.get('error',{}).get('code') in (401,403):
                # Do not send more requests with invalid credentials.
                for rest in qs:
                    target=BASE/'cases'/rest['id']/'result.json'
                    if not target.exists():write_json(target,{'status':'technical_error','reason':'provider_credentials_unavailable','provider':'gemini','model':cfg['model'],'attempt_count':0,'error':result['error']})
                break
    finally:
        provider.close()


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['freeze-a','retrieve','propose-b','freeze','regression','run'])
    args=parser.parse_args()
    {'freeze-a':freeze_a,'retrieve':retrieve,'propose-b':propose_b,'freeze':freeze,'regression':regression,'run':run}[args.command]()
