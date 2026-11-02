"""Offline metrics from frozen B labels and explicit semantic adjudication."""
import json
import math
import statistics
from collections import Counter

from retrieval.core import ROOT, write_json
from .contracts import parse_wire
from .evaluation import BASE, read, verify
from .report import confusion


def summary(values):
    values=[x for x in values if x is not None]
    return {'n':len(values),'mean':statistics.mean(values) if values else None,
        'p95':sorted(values)[math.ceil(.95*len(values))-1] if values else None}


def ratio(values):
    assessed=[v for v in values if type(v) is bool]
    return {'passed':sum(assessed),'assessed':len(assessed),'rate':sum(assessed)/len(assessed) if assessed else None}


def report():
    verify(BASE/'frozen_manifest.json')
    verify(BASE/'questions_a_manifest.json')
    verify(BASE/'retrieval_manifest.json')
    questions=read(BASE/'evaluation_questions.json')['questions']
    labels=read(BASE/'evaluation_labels.json')['labels']
    reviews=read(BASE/'adjudication.json') if (BASE/'adjudication.json').exists() else {'cases':{}}
    rows=[]
    for q in questions:
        folder=BASE/'cases'/q['id']
        result=read(folder/'result.json') if (folder/'result.json').exists() else {'status':'not_executed'}
        wire=None
        if result.get('raw_text'):
            try:wire=parse_wire(result['raw_text'])
            except ValueError:pass
        decision=wire.get('answerable') if isinstance(wire,dict) and type(wire.get('answerable')) is bool else None
        validation=result.get('validation',{})
        output=validation.get('output')
        rows.append(dict(q,**{k:labels[q['id']][k] for k in ['corpus_sufficient','top5_sufficient']},
            raw_answerable=decision,validated_answerable=output['answerable'] if output else None,
            status=result['status'],model=result.get('model'),provider=result.get('provider'),
            output=output,raw_output=wire,validation_errors=validation.get('errors',[]),
            review=reviews['cases'].get(q['id']),
            retrieval_seconds=read(folder/'retrieval.json')['timing']['total_seconds'],
            generation_api_seconds=result.get('seconds'),generation_stage_seconds=result.get('generation_stage_seconds'),
            end_to_end_processing_seconds=result.get('end_to_end_processing_seconds'),error=result.get('error')))
    attempts=[]
    for path in sorted((BASE/'cases').glob('*/attempts/*/result.json')):
        r=read(path)
        attempts.append({'case_id':path.parents[2].name,'attempt':path.parent.name,'status':r['status'],
            'seconds':r.get('seconds'),'error':r.get('error'),'usage':r.get('usage'),
            'model_version':(r.get('raw_response') or {}).get('model_version')})
    claims=[c for r in rows if r['review'] for c in r['review'].get('claims',[])]
    accepted=[r for r in rows if r['raw_answerable'] is True]
    technical=[r for r in rows if r['status']=='technical_error']
    completed=[r for r in rows if r['raw_answerable'] is not None]
    metrics={'questions':100,'model':'gemini-3.5-flash-lite','provider':'gemini','fallback':False,
        'raw_decisions':confusion(rows,'raw_answerable'),'validated_decisions':confusion(rows,'validated_answerable'),
        'status_counts':dict(Counter(r['status'] for r in rows)),
        'answer_correctness':ratio([r['review'].get('answer_correct') for r in accepted if r['review']]),
        'claim_support':ratio([c.get('supported') for c in claims]),
        'citation_validity':ratio([c.get('citations_valid') for c in claims]),
        'citation_context_completeness':ratio([c.get('context_complete') for c in claims]),
        'table_context_completeness':ratio([c.get('context_complete') for c in claims if c.get('tabular')]),
        'review_complete':all(r['review'] is not None and r['review'].get('reviewed') for r in completed),
        'incorrect_answer_ids':[r['id'] for r in accepted if r['review'] and r['review'].get('answer_correct') is False],
        'unsupported_claims':[{'case_id':r['id'],'claim_index':i,**c} for r in rows if r['review'] for i,c in enumerate(r['review'].get('claims',[])) if c.get('supported') is False],
        'citation_problem_ids':[r['id'] for r in accepted if r['validation_errors'] or r['review'] and any(c.get('citations_valid') is False or c.get('context_complete') is False for c in r['review'].get('claims',[]))],
        'corpus_true_top5_false_ids':[r['id'] for r in rows if r['corpus_sufficient'] and not r['top5_sufficient']],
        'technical_error_ids':[r['id'] for r in technical], 'physical_attempt_count':len(attempts),
        'api_error_counts':dict(Counter(str(a['error'].get('code')) if a['error'].get('code') is not None else a['error'].get('type','unknown') for a in attempts if a.get('error'))),
        'latency_seconds':{
            'retrieval':summary([r['retrieval_seconds'] for r in rows]),
            'generation_api_success':summary([r['generation_api_seconds'] for r in completed]),
            'generation_api_all_attempts':summary([a['seconds'] for a in attempts]),
            'generation_stage_including_waits':summary([r['generation_stage_seconds'] for r in rows]),
            'end_to_end_processing_composed':summary([r['end_to_end_processing_seconds'] for r in rows])},
        'latency_note':'E2E is sum of measured retrieval + generation stage including pacing, retries and validation. Freezing/annotation gaps and model startup excluded; not a contiguous live HTTP benchmark.',
        'tokens_reported':{f:sum((a['usage'] or {}).get(f,0) or 0 for a in attempts) for f in ['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']},
        'attempts_without_usage':[{'case_id':a['case_id'],'attempt':a['attempt']} for a in attempts if not a['usage']],
        'token_note':'Only reported usage is summed; failed requests without usage have unknown consumption. Cost not inferred.',
        'by_category':{},'attempts':attempts,'cases':rows}
    for cat in sorted({r['category'] for r in rows}):
        group=[r for r in rows if r['category']==cat]
        groupclaims=[c for r in group if r['review'] for c in r['review'].get('claims',[])]
        metrics['by_category'][cat]={'raw_decisions':confusion(group,'raw_answerable'),
            'validated_decisions':confusion(group,'validated_answerable'),
            'statuses':dict(Counter(r['status'] for r in group)),
            'answer_correctness':ratio([r['review'].get('answer_correct') for r in group if r['raw_answerable'] is True and r['review']]),
            'claim_support':ratio([c.get('supported') for c in groupclaims]),
            'citation_context_completeness':ratio([c.get('context_complete') for c in groupclaims])}
    reasons=[]
    cfg=read(ROOT/'config/evaluation_phase31.json')['acceptance']
    if not metrics['review_complete']:reasons.append('semantic_review_incomplete')
    if metrics['raw_decisions']['false_accept']>cfg['false_accept_max']:reasons.append('confirmed_false_accept')
    if metrics['unsupported_claims']:reasons.append('unsupported_claim')
    for key,minimum in [('answer_correctness',cfg['answer_correctness_min']),('citation_validity',cfg['citation_validity_min']),('table_context_completeness',cfg['table_context_completeness_min'])]:
        if metrics[key]['rate'] is None or metrics[key]['rate']<minimum:reasons.append(key+'_below_target')
    if (metrics['raw_decisions']['acceptance_recall'] or 0)<cfg['acceptance_recall_min']:reasons.append('acceptance_recall_below_target')
    if sum(r['status']=='ok' for r in rows)/100<cfg['technical_completion_min']:reasons.append('technical_completion_below_target')
    for cat,g in metrics['by_category'].items():
        if g['statuses'].get('ok',0)/10<cfg['category_technical_completion_min']:reasons.append(cat+'_technical_completion_below_target')
        recall=g['raw_decisions']['acceptance_recall']
        if recall is not None and recall<cfg['category_acceptance_recall_min']:reasons.append(cat+'_recall_below_target')
    regression=read(BASE/'regression_results.json')
    if not regression['all_passed']:reasons.append('offline_regression_failure')
    metrics['acceptance']={'approved_for_next_review':not reasons,'reasons':reasons,'not_a_production_guarantee':True}
    neg=metrics['raw_decisions']['false_accept']+metrics['raw_decisions']['true_reject']
    metrics['zero_FA_one_sided_95_upper_bound']=1-.05**(1/neg) if neg and metrics['raw_decisions']['false_accept']==0 else None
    write_json(BASE/'metrics.json',metrics)
    md=['# Fase 3.1 — evaluación end-to-end Gemini','',
        'Dataset nuevo congelado antes de inferencia; anotación del agente implementador, sin juez LLM ni revisión humana independiente. Históricos intactos. Gemini únicamente.','',
        '## Métricas','', '```json',json.dumps({k:v for k,v in metrics.items() if k not in ['cases','attempts','by_category']},ensure_ascii=False,indent=2),'```','',
        '## Resultados por categoría','',
        '| Categoría | TA | FA | FR | TR | No evaluables | Estado técnico/contrato |','| --- | ---: | ---: | ---: | ---: | ---: | --- |']
    for cat,g in metrics['by_category'].items():
        c=g['raw_decisions'];md.append(f"| {cat} | {c['true_accept']} | {c['false_accept']} | {c['false_reject']} | {c['true_reject']} | {c['unassessed']} | {g['statuses']} |")
    md+=['','## Análisis individual y artefactos','',
        'Cada caso conserva input.json con los cinco chunks íntegros, retrieval.json, attempts con reservas/JSON bruto/respuesta SDK/errores y result.json con validación. Las etiquetas nunca se enviaron al proveedor. Las citas originales no se reescribieron.','']
    for r in rows:
        md += [f"### {r['id']}",'',r['question'],'',
            f"A={r['corpus_sufficient']}; B={r['top5_sufficient']}; decisión bruta={r['raw_answerable']}; estado={r['status']}.",'',
            '```json',json.dumps({'output':r['output'],'review':r['review'],'validation_errors':r['validation_errors'],'error':r['error']},ensure_ascii=False,indent=2),'```','']
    md+=['## Regresión offline','',f"18 casos; sin nuevas llamadas; aprobada={regression['all_passed']}. Detalle en regression_results.json.",'',
        '## Recomendación','',
        ('Aprobada para revisión del siguiente experimento, sin autorización de despliegue.' if not reasons else 'No aprobada para avanzar con la configuración actual. Esto no descarta la arquitectura; se conservan los fallos y se requiere revisión antes de cambiar cualquier componente.'),
        '', 'Motivos: '+', '.join(reasons), '',
        'No se ajustó ni repitió ninguna generación por su calidad. No se implementó OpenAI, frontend ni despliegue.']
    (BASE/'report.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    print(json.dumps({k:metrics[k] for k in ['status_counts','raw_decisions','answer_correctness','claim_support','acceptance']},indent=2))


if __name__=='__main__':report()
