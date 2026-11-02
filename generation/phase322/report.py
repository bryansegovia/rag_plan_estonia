"""Offline report: frozen known contexts plus explicit post-run semantic review."""
from collections import Counter

from retrieval.core import write_json
from generation.evaluation_report import summary, ratio
from generation.report import confusion
from generation.contracts import parse_wire
from generation.evaluation import verify
from .service import BASE, read


def raw(stage):
    if not stage or not stage.get('raw_text'):return None
    try:return parse_wire(stage['raw_text'])
    except ValueError:return None


def report():
    verify(BASE/'frozen_manifest.json');verify(BASE/'prepared_manifest.json')
    review=read(BASE/'adjudication.json') if (BASE/'adjudication.json').exists() else {'cases':{}}
    rows=[];stages={'stage1':[],'stage2':[]};attempts=[]
    for case in read(BASE/'cases.json')['cases']:
        folder=BASE/'cases'/case['id']
        result=read(folder/'result.json')
        s1=read(folder/'stage1/result.json')
        s2=read(folder/'stage2/result.json') if (folder/'stage2/result.json').exists() else None
        for name,s in [('stage1',s1),('stage2',s2)]:
            if s:stages[name].append(s)
            for path in sorted((folder/name/'attempts').glob('*/result.json')):
                a=read(path);attempts.append({'case_id':case['id'],'stage':name,'attempt':path.parent.name,
                    'status':a['status'],'seconds':a.get('seconds'),'usage':a.get('usage'),'error':a.get('error'),
                    'model_version':(a.get('raw_response') or {}).get('model_version')})
        wire=raw(s2)
        decision=wire.get('answerable') if type(wire) is dict and type(wire.get('answerable')) is bool else None
        public=result['public_output']
        rows.append(dict(case,top5_sufficient=case['historical_B'],raw_answerable=decision,
            public_answerable=public['answerable'] if public else None,result=result,
            requirements=raw(s1),support=wire,review=review['cases'].get(case['id'])))
    validgold=[r for r in rows if not r['gold_disputed']]
    claims=[c for r in rows if r['review'] for c in r['review'].get('claims',[])]
    incorrect_support=[{'case_id':r['id'],**x} for r in rows if r['review'] for x in r['review'].get('incorrectly_supported_requirements',[])]
    incorrect_claims=[{'case_id':r['id'],'claim_index':i,**c} for r in rows if r['review'] for i,c in enumerate(r['review'].get('claims',[])) if c.get('supported') is False]
    metrics={'known_regression_only':True,'not_a_blind_benchmark':True,'case_count':len(rows),
        'model':read(BASE.parent.parent/'config/generation_phase322.json')['model'],'provider':'gemini','fallback':False,
        'raw_decisions_undisputed':confusion(validgold,'raw_answerable'),
        'public_decisions_undisputed':confusion(validgold,'public_answerable'),
        'historical_B_matrix_including_dispute_not_for_improvement_claims':confusion(rows,'raw_answerable'),
        'gold_disputed_ids':[r['id'] for r in rows if r['gold_disputed']],
        'decomposition_complete':ratio([r['review'].get('decomposition_complete') for r in rows if r['review']]),
        'decomposition_errors':[{'case_id':r['id'],'errors':r['review'].get('decomposition_errors',[])} for r in rows if r['review'] and r['review'].get('decomposition_errors')],
        'incorrectly_supported_requirements':incorrect_support,
        'visible_claim_support':ratio([c.get('supported') for c in claims]),
        'unsupported_visible_propositions':incorrect_claims,
        'citation_context_complete':ratio([c.get('citation_context_complete') for c in claims]),
        'citation_or_locator_problem_ids':[r['id'] for r in rows if r['review'] and r['review'].get('citation_problems')],
        'semantic_review_complete':all(r['review'] and r['review'].get('reviewed') for r in rows),
        'status_counts':dict(Counter(r['result']['status'] for r in rows)),
        'stages':{},'groups':{},'physical_generation_calls':len(attempts),
        'completed_generation_calls':sum(a['status']=='ok' for a in attempts),
        'api_errors':[a for a in attempts if a['error']],
        'end_to_end_latency_seconds':summary([r['result']['end_to_end_seconds'] for r in rows]),
        'tokens_total':{k:sum(r['result']['tokens_reported'][k] for r in rows) for k in ['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']},
        'estimated_cost':None,'cost_note':'No prices assumed; SDK reports usage tokens but no monetary billing applicable to this account.',
        'latency_note':'Two inference stages plus pacing/local validation; historical contexts reused. No current retrieval latency. Preparation, tests, annotation and discovery excluded.',
        'cases':rows,'attempts':attempts}
    for name,items in stages.items():
        metrics['stages'][name]={'count':len(items),'status_counts':dict(Counter(s['status'] for s in items)),
            'latency_api_seconds':summary([s['api_seconds'] for s in items]),
            'latency_including_pacing_validation_seconds':summary([s['stage_seconds'] for s in items]),
            'tokens':{k:sum(s['tokens_reported'][k] for s in items) for k in ['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']},
            'attempt_count':sum(s['attempt_count'] for s in items),
            'api_errors':[e for s in items for e in s['api_errors']],
            'attempts_without_usage':sum(s['attempts_without_usage'] for s in items),'estimated_cost':None}
    for group in ['smoke','phase31']:
        g=[r for r in rows if r['group']==group];undisputed=[r for r in g if not r['gold_disputed']]
        metrics['groups'][group]={'count':len(g),'disputed':sum(r['gold_disputed'] for r in g),
            'raw_decisions_undisputed':confusion(undisputed,'raw_answerable'),
            'public_decisions_undisputed':confusion(undisputed,'public_answerable'),
            'status_counts':dict(Counter(r['result']['status'] for r in g))}
    metrics['context_deterioration_ids']=[r['id'] for r in rows if r['review'] and r['review'].get('context_deterioration') is True]
    metrics['stage1_error_ids']=[r['id'] for r in rows if r['result']['stage1_status']!='ok']
    answerable=[r for r in validgold if r['historical_B']]
    metrics['answerable_pipeline_completion']={'completed':sum(r['result']['status']=='ok' and r['public_answerable'] is True for r in answerable),'total':len(answerable)}
    previous=BASE.parent/'phase321/cases'
    recovered=[]
    for r in rows:
        old=read(previous/r['id']/'result.json')
        if old['stage1_status']!='ok':
            recovered.append({'id':r['id'],'historical_B':r['historical_B'],'current_status':r['result']['status'],'public_answerable':r['public_answerable']})
    metrics['previous_stage1_blocks']=recovered
    metrics['artifact_integrity']=read(BASE/'artifact_integrity.json')
    metrics['regression_targets_met']=bool(metrics['semantic_review_complete'] and
        metrics['raw_decisions_undisputed']['false_accept']==0 and not incorrect_support and not incorrect_claims and
        not metrics['decomposition_errors'] and not metrics['context_deterioration_ids'] and
        all(r['review'] is not None and r['review'].get('context_deterioration') is False for r in rows) and
        metrics['artifact_integrity']['all_passed'] and not metrics['stage1_error_ids'] and
        all(r['result']['status']=='ok' for r in rows) and metrics['raw_decisions_undisputed']['false_reject']==0)
    metrics['production_approved']=False
    write_json(BASE/'metrics.json',metrics)
    lines=['# Fase 3.2.2 — regresión de dos etapas','',
        '27 casos conocidos: 18 históricos y nueve problemáticos. No es un conjunto nuevo, ciego ni independiente. No se ajustó ninguna generación por calidad.','',
        'La semántica se adjudica offline por el agente implementador; validación de contratos/procedencia no demuestra entailment. multichunk-08 conserva su B histórico disputado y queda fuera de la matriz no disputada.','',
        '## Métricas','', '```json',__import__('json').dumps({k:v for k,v in metrics.items() if k not in ['cases','attempts']},ensure_ascii=False,indent=2),'```','',
        '## Casos','', '| Caso | Grupo | B histórico | Disputa | Decisión bruta | Pública | Estado |','| --- | --- | --- | --- | --- | --- | --- |']
    for r in rows:lines.append(f"| {r['id']} | {r['group']} | {r['historical_B']} | {r['gold_disputed']} | {r['raw_answerable']} | {r['public_answerable']} | {r['result']['status']} |")
    for r in rows:
        lines += ['',f"## {r['id']}",'',r['question'],'','```json',__import__('json').dumps({'requirements':r['requirements'],'support':r['support'],'public_output':r['result']['public_output'],'review':r['review']},ensure_ascii=False,indent=2),'```']
    lines += ['','## Artefactos','',
        'Cada cases/<id>/ conserva historical_input.json, historical_retrieval.json, evidence_catalog.json, stage1/input.json/schema.json/result.json/attempts, requirements.json/requirements_manifest.json, stage2/input.json/schema.json/result.json/attempts, public_output.json y result.json. Los inputs enviados no incluyen etiquetas ni respuestas esperadas.','',
        'Sin estimación monetaria: SDK/API no entregó precios aplicables ni cargo monetario. Sin nuevas consultas de retrieval. Sin fallback, frontend ni despliegue.']
    (BASE/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(__import__('json').dumps({k:metrics[k] for k in ['status_counts','raw_decisions_undisputed','regression_targets_met','physical_generation_calls']},indent=2))


if __name__=='__main__':report()
