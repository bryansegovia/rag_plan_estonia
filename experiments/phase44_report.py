"""Offline paired Top10/Top20 comparison. No provider calls or quality tuning."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json

from experiments.phase44_top10 import BASE, COMPARATOR, ROOT, ORIGINAL, PROMPT, read, sha, verify, verify_run
from experiments.phase44_inspect import sync_identical_reviews
from experiments.phase43_report import distribution, raw_accepts
from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context
from retrieval.core import write_json


def change(new,old):
    return {'top10':new,'top20':old,'absolute_top10_minus_top20':new-old if new is not None and old is not None else None,
        'percent_top10_vs_top20':100*(new-old)/old if new is not None and old else None}


def main():
    if (BASE/'manifest.json').exists():raise RuntimeError('Already frozen; no overwrite')
    verify_run();manual=sync_identical_reviews();reviews={r['id']:r for r in manual['reviews']}
    old=read(COMPARATOR/'results.json');old_by={c['id']:c for c in old['cases']}
    old_reviews={r['id']:r for r in read(COMPARATOR/'semantic_review.json')['reviews']}
    labels=read(BASE/'cases.json')['cases'];rows=[];comparisons=[];citations=[];matrix=Counter();cats=defaultdict(Counter)
    attempts=[]
    for label in labels:
        cid=label['id'];folder=BASE/'cases'/cid
        result=read(folder/'result.json') if (folder/'result.json').exists() else None
        output=result.get('public_output') if result else None
        accepted=output['answerable'] if result and result['status']=='ok' and output else None
        category=('TA' if label['B10'] else 'FA') if accepted else ('FR' if label['B10'] else 'TR') if accepted is False else 'non-evaluable'
        matrix[category]+=1;cats[label['category']][category]+=1
        rows.append({**label,'classification_vs_B10':category,'answerable':accepted,'result':result,
            'input_path':(folder/'stage2_payload.json').relative_to(ROOT).as_posix(),'input_sha256':sha(folder/'stage2_payload.json')})
        previous=old_by[cid];po=previous['result'].get('public_output')
        new_correct=accepted is True and cid in reviews and reviews[cid]['answer_correct'] and reviews[cid]['requirements_complete']
        old_correct=bool(po and po['answerable'] and cid in old_reviews and old_reviews[cid]['answer_correct'])
        comparisons.append({'id':cid,'A':label['A'],'B5':label['B5'],'B10':label['B10'],'B20':label['B20'],
            'Top10_classification':category,'Top20_classification':previous['classification_vs_B20'],
            'Top10_correct_answer':new_correct,'Top20_correct_answer':old_correct,
            'correct_only_Top10':new_correct and not old_correct,'correct_only_Top20':old_correct and not new_correct,
            'Top10_public_output':output,'Top20_public_output':po,
            'Top10_status':result['status'] if result else 'not_attempted','Top20_status':previous['result']['status'],
            'citation_chunk_set_changed':set((output or {}).get('evidence',[]))!=set((po or {}).get('evidence',[])),
            'homogeneous_Phase43R_transport':previous['result'].get('recovery_origin')!='reused_original_success',
            'extra_Top20_chunks':read(ORIGINAL/'cases'/cid/'frozen_ranking.json')[10:20]})
        for p in sorted((folder/'stage2/attempts').glob('*/result.json')):attempts.append({'id':cid,'path':p.relative_to(ROOT).as_posix(),**read(p)})
        if accepted:
            assert cid in reviews,'Missing review:'+cid
            assert {c['claim_id'] for c in reviews[cid]['claims']}=={c['claim_id'] for c in output['claims']}
            original=read(folder/'input.json');catalog=read(folder/'evidence_catalog.json')
            for claim in output['claims']:
                for cit in claim['citations']:
                    literal=resolve({k:cit[k] for k in ['chunk_id','evidence_id']},original,catalog)
                    valid=all(cit[k]==v for k,v in literal.items()) and cit['citation_context']==context(literal)
                    adj=cit.get('adjacent_context');adj_valid=None
                    if adj:
                        a=adj['source'];literal_a=resolve({k:a[k] for k in ['chunk_id','evidence_id']},original,catalog)
                        adj_valid=all(a[k]==v for k,v in literal_a.items()) and a['citation_context']==context(literal_a) and a['chunk_id']==cit['chunk_id']
                    citations.append({'id':cid,'claim_id':claim['claim_id'],'chunk_id':cit['chunk_id'],'evidence_id':cit['evidence_id'],
                        'valid':valid,'adjacent_valid':adj_valid,'citation_context_status':cit['citation_context']['status'],'table_context_status':cit['table_context']['status']})
    accepted_ids={c['id'] for c in rows if c['answerable'] is True}
    assert set(reviews)==accepted_ids,'Unexpected or unreviewed accepted answer'
    claims=[c for r in reviews.values() for c in r['claims']]
    unsupported=[{'id':r['id'],**c} for r in reviews.values() for c in r['claims'] if not c['supported']]
    incorrect=[{'id':r['id'],**c} for r in reviews.values() for c in r['claims'] if not c['factually_correct']]
    bad_answers=[r['id'] for r in reviews.values() if not r['answer_correct']]
    partial=[r['id'] for r in reviews.values() if not r['requirements_complete']]
    invalid=[c for c in citations if not c['valid'] or c['adjacent_valid'] is False]
    completed=[c for c in rows if c['answerable'] is not None]
    stages=[c['result']['stage2'] for c in rows if c['result']]
    usages=[a['usage'] for a in attempts if a.get('usage')]
    keys=['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']
    tokens={k:distribution([u.get(k,0) or 0 for u in usages]) for k in keys}
    latency={'Stage2_with_pacing':distribution([s['stage_seconds'] for s in stages]),
        'final_completed_API':distribution([s['seconds'] for s in stages if s.get('finish_reason')=='STOP']),
        'end_to_end':distribution([c['result']['end_to_end_seconds'] for c in rows if c['result']])}
    old_stages=[c['result']['stage2'] for c in old['cases']]
    old_latency={'Stage2_with_pacing':distribution([s['stage_seconds'] for s in old_stages]),
        'final_completed_API':distribution([s['seconds'] for s in old_stages if s.get('finish_reason')=='STOP']),
        'end_to_end':distribution([c['result']['end_to_end_seconds'] for c in old['cases']])}
    token_comparison={k:change(tokens[k]['sum'],old['metrics']['cost']['logical_cohort_50']['reported_totals'][k]) for k in keys}
    latency_comparison={k:{stat:change(latency[k][stat],old_latency[k][stat]) for stat in ['mean','p95','max']} for k in latency}
    homogeneous=[c for c in rows if c['result'] and old_by[c['id']]['result'].get('recovery_origin')!='reused_original_success']
    homogeneous_comparison={k:change(sum(c['result']['stage2']['tokens_reported'][k] for c in homogeneous),sum(old_by[c['id']]['result']['stage2']['tokens_reported'][k] for c in homogeneous)) for k in keys}
    homogeneous_latency={k:change(
        distribution([c['result']['stage2'][field] for c in homogeneous])[stat],
        distribution([old_by[c['id']]['result']['stage2'][field] for c in homogeneous])[stat])
        for k,field,stat in [('Stage2_mean','stage_seconds','mean'),('Stage2_p95','stage_seconds','p95'),('API_mean','seconds','mean'),('API_p95','seconds','p95')]}
    retrieval_n=sum(c['A'] and c['B10'] for c in labels);retrieval_d=sum(c['A'] for c in labels)
    answer_rate=(len(reviews)-len(bad_answers))/len(reviews) if reviews else None
    claim_rate=(len(claims)-len(incorrect))/len(claims) if claims else None
    contract=[c['id'] for c in rows if c['result'] and c['result']['status'] in ['validation_error','structured_output_error']]
    known_FR=old['metrics']['false_rejects']
    metrics={'matrix_vs_B10':{k:matrix[k] for k in ['TA','FA','FR','TR','non-evaluable']},
        'acceptance_B10_true':{'accepted':matrix['TA'],'total':sum(c['B10'] for c in labels),'rate':matrix['TA']/sum(c['B10'] for c in labels)},
        'retrieval_coverage':{'A_true_B10_true':retrieval_n,'A_true':retrieval_d,'rate':retrieval_n/retrieval_d},
        'unsupported_claims':len(unsupported),'incorrect_claims':len(incorrect),'invalid_public_citations':len(invalid),'partial_leakage':len(partial),
        'answer_correctness':answer_rate,'claim_correctness':claim_rate,'accepted_answers_reviewed':len(reviews),'claims_reviewed':len(claims),'citations_reviewed':len(citations),
        'incorrect_or_incomplete_answers':bad_answers,'incomplete_accepted_answers':partial,
        'false_accepts':[c['id'] for c in rows if c['classification_vs_B10']=='FA'],
        'false_rejects':[c['id'] for c in rows if c['classification_vs_B10']=='FR'],'contract_failures':contract,
        'blocked_raw_ID_citation_errors':[{'id':c['id'],'errors':c['result']['stage2'].get('validation',{}).get('errors')} for c in rows if c['result'] and c['result']['status']=='validation_error'],
        'decomposition':{'complete':49,'total':50,'rate':.98,'policy':'Frozen Phase324 judgment; potential narrowing in rev1-multichunk-01 unchanged.'},
        'completion':{'completed':len(completed),'total':50,'rate':len(completed)/50},
        'categories':{k:{x:v[x] for x in ['TA','FA','FR','TR','non-evaluable']} for k,v in cats.items()},
        'stage1_calls':0,'retrieval_calls':0,'generation_requests':len(attempts),'retries':len(attempts)-len(stages),
        'API_errors_by_code':dict(Counter(str(a['error'].get('code')) for a in attempts if a.get('error'))),
        'tokens':tokens,'attempts_without_usage':len(attempts)-len(usages),'monetary_cost':None,
        'token_note':'Actual SDK usage, not pacing estimates. Missing usage is unknown, never zero billing; no assumed prices.',
        'latency_seconds':latency,'Top20_latency_seconds':old_latency,
        'tokens_vs_Top20':token_comparison,'latency_vs_Top20':latency_comparison,
        'homogeneous_44_pairs':{'paired_cases':len(homogeneous),'tokens':homogeneous_comparison,'latency':homogeneous_latency},
        'TA_delta':matrix['TA']-old['metrics']['matrix_vs_B20']['TA'],'FR_delta':matrix['FR']-old['metrics']['matrix_vs_B20']['FR'],
        'correct_answers_only_Top10':[c['id'] for c in comparisons if c['correct_only_Top10']],
        'correct_answers_only_Top20':[c['id'] for c in comparisons if c['correct_only_Top20']],
        'B10_false_B20_true':[c['id'] for c in labels if not c['B10'] and c['B20']],
        'known_five_Top20_FR_Top10_outcomes':{c['id']:c['classification_vs_B10'] for c in rows if c['id'] in known_FR},
        'raw_accepts_B10_false_before_validation':[c['id'] for c in rows if not c['B10'] and c['result'] and raw_accepts(c['result']['stage2'])]}
    gates={'retrieval_coverage_90':retrieval_n/retrieval_d>=.9,'FA_zero':matrix['FA']==0,'unsupported_zero':not unsupported,
        'incorrect_zero':not incorrect,'invalid_public_citations_zero':not invalid,'partial_leakage_zero':not partial,
        'answer_correctness_95':answer_rate is not None and answer_rate>=.95,'claim_correctness_95':claim_rate is not None and claim_rate>=.95,
        'decomposition_98':True,'completion_98':len(completed)/50>=.98}
    complete=len(stages)==50 and not any(c['result'] and c['result']['status']=='technical_error' for c in rows)
    small_loss=len(metrics['correct_answers_only_Top20'])<=1 and matrix['TA']>=old['metrics']['matrix_vs_B20']['TA']-1
    significant_saving=(token_comparison['prompt_token_count']['percent_top10_vs_top20'] is not None and token_comparison['prompt_token_count']['percent_top10_vs_top20']<=-30
        and (latency['Stage2_with_pacing']['mean']<old_latency['Stage2_with_pacing']['mean'] or latency['final_completed_API']['mean']<old_latency['final_completed_API']['mean']))
    decision='INCONCLUSIVE'
    if complete:
        if not all(gates.values()) or not small_loss:decision='RECOMMEND_TOP20'
        elif significant_saving:decision='RECOMMEND_TOP10'
    result={'schema_version':'phase44.results.v1','decision':decision,'production_approved':False,'dataset_role':'DEVELOPMENT / REGRESSION SET',
        'metrics':metrics,'gates':gates,'selection_policy_checks':{'small_loss':small_loss,'significant_saving':significant_saving,'technical_comparison_complete':complete},
        'cases':rows,'comparison':comparisons,'attempts':attempts,'quality_regenerations':0,'semantic_components_modified':False,'only_experimental_variable':'K=20 -> K=10'}
    semantic={'method':manual['method'],'human_signoff':False,'reviews':manual['reviews'],'failure_reviews':manual.get('failure_reviews',[]),
        'citation_checks':citations,'unsupported_claims':unsupported,'incorrect_claims':incorrect,'incorrect_answers':bad_answers,'partial_answers':partial,'invalid_public_citations':invalid}
    write_json(BASE/'results.json',result);write_json(BASE/'metrics.json',metrics);write_json(BASE/'semantic_review.json',semantic)
    lines=['# Phase 4.4 — Dense Top10 End-to-End Controlled Comparison','',f'**{decision}** — solo candidato; producción no modificada ni aprobada.','',
        'Reserved v1 es DEVELOPMENT / REGRESSION SET; no es benchmark independiente. Único cambio experimental: primeros10 en lugar de20 chunks originales. Se conservan modelo gemini-3.5-flash-lite, temperatura0, maxoutput4096, prompt, Stage1, Stage2, renderer, validadores y transporte Phase43R con pertenencia exacta deIDs local. No hubo retrieval, query expansion, reranker ni selector.',
        '', '## Gold y cobertura', '',
        'B10 se fijó antes de generar a partir de la adjudicación offline dePhase4.1, verificando prefijos/testigos/offsets. No usa las respuestas nuevas. La matriz A/B5/B10/B20 de50 casos está en cases.json; las justificaciones porrequirement en b10_adjudication.json.',
        f"Cobertura: {retrieval_n}/{retrieval_d} = {100*retrieval_n/retrieval_d:.2f}%. B10=false/B20=true: {metrics['B10_false_B20_true']}.",
        'multichunk-02 pierde la fila deVivienda149 enrank18, aunque conservaDigitalización150 enrank5. domain_entity_program_confusion-01 pierde166 enrank11 (tablero ycatálogo deQuitoalaVista), mientras167 enrank10 solo ofrecegobernanza general y213 otroprograma. Es pérdida real decobertura, no ruido que deba contarse como evidencia.',
        '', '## Resultados', '',f"Top10: {metrics['matrix_vs_B10']}. Top20: {old['metrics']['matrix_vs_B20']}.",
        f"Acceptance B10=true: {matrix['TA']}/{sum(c['B10'] for c in labels)}. Completion: {len(completed)}/50. TA delta={metrics['TA_delta']}; FR delta={metrics['FR_delta']}. Los denominadores y etiquetas B10/B20 son diferentes; unTRnuevo por pérdida decontexto no es una respuesta recuperada.",
        f"Claims sin sustento={len(unsupported)}, incorrectos={len(incorrect)}, citas públicas inválidas={len(invalid)}, fuga parcial={len(partial)}. Contract failures={contract}.",
        'Aceptaciones incorrectas/incompletas: '+str(bad_answers)+'. La revisión distingue verdad de cada claim de completitud de la respuesta a todos los requisitos gold; un texto literalmente cierto puede no responder la relación/programa solicitado.',
        f"Respuesta correcta={answer_rate}; claim correcto={claim_rate}; descomposición49/50 reutilizada. Revisados {len(reviews)} aceptados, {len(claims)} claims y {len(citations)} citas.",
        '', '| Categoría | TA | FA | FR | TR | NE |','|---|---:|---:|---:|---:|---:|']
    for cat,counts in cats.items():lines.append('| '+cat+' | '+' | '.join(str(counts[k]) for k in ['TA','FA','FR','TR','non-evaluable'])+' |')
    lines+=['','## Gates y política congelada','', '```json',json.dumps({'gates':gates,'tradeoff':result['selection_policy_checks']},indent=2),'```',
        'La política anterior a las llamadas define pérdida pequeña como máximo una respuesta previamente correcta perdida y TA no inferior en más deuno; ahorro significativo como ≥30% de prompt tokens con mejora de latencia media Stage2 oAPI. No se ajustó tras observar resultados.',
        '', '## Comparación porcaso', '',
        'Correctos soloTop10: '+str(metrics['correct_answers_only_Top10'])+'. Correctos soloTop20: '+str(metrics['correct_answers_only_Top20'])+'.',
        'Los cincoFR previos, sin correcciones: '+str(metrics['known_five_Top20_FR_Top10_outcomes'])+'.',
        'Resultados públicos completos, fuentes citadas y los diez chunks adicionales deTop20 se guardan en results.json→comparison. No se atribuyen errores causalmente adistractores a partir deuna sola generación. Las pérdidas estructurales deB10 se distinguen de variación en flags/contratos.',
        '', '## Tokens y latencia', '',
        'Delta firmado = Top10−Top20; porcentaje relativo aTop20. Uso real SDK; no precios ni coste monetario asumidos. Stage2 incluye pacing; la latenciaAPI final se compara porseparado.',
        '', '```json',json.dumps({'tokens':token_comparison,'latency':latency_comparison,'homogeneous_44':metrics['homogeneous_44_pairs']},ensure_ascii=False,indent=2),'```',
        'Limitación: seis outputs Top20 reutilizados dePhase4.3 usaron enums remotos; los44 restantes usan el mismo transporte Phase43R queTop10. Por eso se informa también el subconjunto homogéneo44, sin excluir casos porcalidad. El mismoIDdemodelo no elimina variación debackend/inferencia; no se hicieron repeticiones porcalidad.',
        '', '## Revisión semántica', '']
    for r in manual['reviews']:
        lines+=['### '+r['id'],'',r.get('review_origin','new offline review'),'',r['notes'],'']
        for claim in r['claims']:lines.append('- '+claim['claim_id']+': '+claim['analysis'])
    for r in manual.get('failure_reviews',[]):lines+=['### '+r['id'],'',r['reason'],'']
    lines+=['','## Matriz A / B5 / B10 / B20 congelada','',
        '| id | A | B5 | B10 | B20 | Resultado10 | Resultado20 |','|---|---|---|---|---|---|---|']
    for c in comparisons:lines.append('| '+c['id']+' | '+' | '.join(str(c[k]).lower() for k in ['A','B5','B10','B20'])+' | '+c['Top10_classification']+' | '+c['Top20_classification']+' |')
    lines+=['','## Integridad y ejecución','',f"Tests locales: {read(BASE/'local_tests.json')['tests']} aprobados. Stage1=0, retrieval=0, requestsGemini={len(attempts)}, retries={metrics['retries']}, erroresAPI={metrics['API_errors_by_code']}.",
        'No hubo quality regeneration ni arreglos deFR/multichunk-02. Inputs, gold y protocolo se congelaron antes de las llamadas. Corpus, índice y artefactos históricos verificados porhash; manifest.json incluye los hashes finales. Configuración activa sin cambios.',
        '', '## Decisión y STOP','',
        'Esta recomendación compara candidatos de desarrollo. No aprueba producción ni crea Reservedv2. No se inicia otra fase ni se modifica la configuración activa.',
        '', 'STOP.', '',decision,'']
    report=ROOT/'reports/phase44_top10_comparison.md';report.write_text('\n'.join(lines),encoding='utf8')
    verify_run()
    if read(BASE/'index_before.json')!=read(BASE/'index_after.json'):raise RuntimeError('Index changed')
    files=[p for p in BASE.rglob('*') if p.is_file()]+[report]+list((ROOT/'experiments').glob('phase44_*.py'))+list((ROOT/'tests_phase44').glob('*.py'))
    write_json(BASE/'manifest.json',{'schema_version':'phase44.manifest.v1','created_at_utc':datetime.now(timezone.utc).isoformat(),'decision':decision,
        'production_approved':False,'historical_integrity_verified':True,'historical_files_verified':len(read(BASE/'protected.json')),
        'frozen_B10_sha256':sha(BASE/'b10_adjudication.json'),'protocol_sha256':sha(BASE/'protocol.json'),
        'system_prompt_sha256':sha(PROMPT),'config_sha256':sha(ORIGINAL/'config.json'),
        'index_before':read(BASE/'index_before.json'),'index_after':read(BASE/'index_after.json'),
        'stage1_calls':0,'retrieval_calls':0,'reindex_calls':0,'quality_regenerations':0,'only_variable':'K',
        'artifact_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in files},'self_hash_excluded':True,'automatic_next_phase':False})
    print(json.dumps({'decision':decision,'matrix':metrics['matrix_vs_B10'],'gates':gates,'tokens':token_comparison,'latency':latency_comparison},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
