"""Offline reporting. No automatic semantic adjudication or provider calls."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import mean
import json
import math

from experiments.phase43_top20_e2e import BASE, OLD, ROOT, read, sha, verify
from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context
from retrieval.core import write_json


def distribution(values):
    if not values:return {'count':0,'mean':None,'p95':None,'max':None,'sum':None}
    values=sorted(values)
    return {'count':len(values),'mean':mean(values),'p95':values[math.ceil(.95*len(values))-1],
            'max':max(values),'sum':sum(values),'p95_method':'nearest rank'}


def raw_accepts(stage):
    try:
        return json.loads(stage.get('raw_text') or 'null').get('answerable') is True
    except (ValueError,TypeError,AttributeError):
        return None


def main():
    if (BASE/'manifest.json').exists():raise RuntimeError('Final report already frozen')
    verify(read(BASE/'protected_before.json'));verify(read(BASE/'frozen_manifest.json')['files'])
    if read(BASE/'index_before.json')!=read(BASE/'index_after.json'):raise RuntimeError('Index changed')
    old={c['id']:c for c in read(OLD/'regression_outputs.json')['cases'] if c['id'].startswith('rev1-')}
    old_B={c['id']:c['B5_frozen'] for c in read(ROOT/'data/phase41_retrieval_expansion/b10_b20_adjudication.json')['cases']}
    cases=[];attempts=[];matrix=Counter();categories=defaultdict(Counter);comparison=[];citation_checks=[]
    for label in read(BASE/'cases.json')['cases']:
        folder=BASE/'cases'/label['id'];stored=read(folder/'result.json') if (folder/'result.json').exists() else None
        public=stored['public_output'] if stored else None
        valid=stored is not None and stored['status']=='ok' and public is not None
        decision=public['answerable'] if valid else None
        classification=('TA' if decision and label['B20'] else 'FA' if decision else 'FR' if label['B20'] else 'TR') if valid else 'non-evaluable'
        matrix[classification]+=1;categories[label['category']][classification]+=1
        previous=old[label['id']]
        cases.append({**label,'classification_vs_B20':classification,'answerable':decision,
            'status':stored['status'] if stored else 'not_attempted','public_output':public,
            'input_path':(folder/'stage2_payload.json').relative_to(ROOT).as_posix(),'input_sha256':sha(folder/'stage2_payload.json'),
            'result_path':(folder/'result.json').relative_to(ROOT).as_posix() if stored else None,
            'stage2':stored['stage2'] if stored else None,'end_to_end_seconds':stored['end_to_end_seconds'] if stored else None})
        for path in sorted((folder/'stage2/attempts').glob('*/result.json')):
            attempts.append({'id':label['id'],'path':path.relative_to(ROOT).as_posix(),**read(path)})
        comparison.append({'id':label['id'],'previous_answerable':previous['answerable'],
            'previous_B5':old_B[label['id']],'B20':label['B20'],'new_answerable':decision,
            'new_classification':classification,'previous_answer':(previous.get('public_output') or {}).get('answer'),
            'new_answer':public.get('answer') if public else None,
            'previous_TA_now_FR':old_B[label['id']] and previous['answerable'] and classification=='FR',
            'previous_TR_now_FA':not old_B[label['id']] and not previous['answerable'] and classification=='FA',
            'decision_changed':decision!=previous['answerable'] if valid else None,
            'previous_citations':(previous.get('public_output') or {}).get('claims',[]),
            'new_citations':public.get('claims',[]) if public else None})
        if decision:
            original=read(folder/'input.json');catalog=read(folder/'evidence_catalog.json')
            for claim in public['claims']:
                for cit in claim['citations']:
                    source=resolve({k:cit[k] for k in ['chunk_id','evidence_id']},original,catalog)
                    literal=all(cit[k]==v for k,v in source.items()) and cit['citation_context']==context(source)
                    adj=cit.get('adjacent_context');adjvalid=None
                    if adj:
                        s=adj['source'];rr=resolve({k:s[k] for k in ['chunk_id','evidence_id']},original,catalog)
                        adjvalid=all(s[k]==v for k,v in rr.items()) and s['citation_context']==context(rr) and s['chunk_id']==cit['chunk_id']
                    citation_checks.append({'id':label['id'],'claim_id':claim['claim_id'],'evidence_id':cit['evidence_id'],
                        'literal_and_provenance_valid':literal,'adjacent_valid':adjvalid,
                        'citation_context_status':cit['citation_context']['status'],'table_context_status':cit['table_context']['status']})
    accepted=[c for c in cases if c['answerable'] is True]
    manual=read(BASE/'manual_review.json')
    reviews={r['id']:r for r in manual['reviews']}
    assert set(reviews)=={c['id'] for c in accepted},'All accepted answers require offline review'
    for c in accepted:
        assert len(reviews[c['id']]['claims'])==len(c['public_output']['claims'])
    claim_reviews=[r for review in reviews.values() for r in review['claims']]
    incorrect=sum(not r['factually_correct'] for r in claim_reviews)
    unsupported=sum(not r['supported'] for r in claim_reviews)
    badanswers=sum(not r['answer_correct'] for r in reviews.values())
    partial=sum(not r['requirements_complete'] for r in reviews.values())
    invalid=sum(not r['literal_and_provenance_valid'] or r['adjacent_valid'] is False for r in citation_checks)
    completion=sum(c['answerable'] is not None for c in cases)/50
    answer_rate=(len(accepted)-badanswers)/len(accepted) if accepted else None
    claim_rate=(len(claim_reviews)-incorrect)/len(claim_reviews) if claim_reviews else None
    errors=[{'id':a['id'],'error':a['error'],'seconds':a['seconds']} for a in attempts if a.get('error')]
    usages=[a['usage'] for a in attempts if a.get('usage')]
    token_keys=['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']
    stages=[c['stage2'] for c in cases if c['stage2']]
    matched=[]
    for c in cases:
        if c['stage2'] and c['stage2']['attempts_without_usage']<c['stage2']['attempt_count']:
            previous=old[c['id']]['stages']['stage2']
            matched.append({'id':c['id'],'old_input_tokens':previous['tokens_reported']['prompt_token_count'],
                'new_input_tokens':c['stage2']['tokens_reported']['prompt_token_count'],
                'input_token_ratio':c['stage2']['tokens_reported']['prompt_token_count']/previous['tokens_reported']['prompt_token_count'],
                'same_visible_answer':c['public_output']==old[c['id']]['public_output'] if c['public_output'] else old[c['id']]['public_output']==c['public_output']})
    costs={'SDK_usage_available_attempts':len(usages),'attempts_without_usage':len(attempts)-len(usages),
        'actual_reported_attempt_token_distributions':{k:distribution([u.get(k,0) or 0 for u in usages]) for k in token_keys},
        'actual_reported_case_token_distributions':{k:distribution([c['stage2']['tokens_reported'][k] for c in cases if c['stage2'] and c['stage2']['attempts_without_usage']<c['stage2']['attempt_count']]) for k in token_keys},
        'reported_totals':{k:sum(u.get(k,0) or 0 for u in usages) if usages else None for k in token_keys},
        'estimated_monetary_cost':None,'note':'Only SDK-reported usage. Failed attempts without usage have unknown consumption, not zero billing. No assumed prices.'}
    metrics={'cases':50,'A_true':33,'B20_true':32,'matrix_vs_B20':{k:matrix[k] for k in ['TA','FA','FR','TR','non-evaluable']},
        'acceptance_among_B20_true':{'accepted':matrix['TA'],'denominator':32,'rate':matrix['TA']/32,
            'evaluable_B20_true':matrix['TA']+matrix['FR']},
        'acceptance_precision':matrix['TA']/(matrix['TA']+matrix['FA']) if accepted else None,
        'acceptance_recall_evaluable':matrix['TA']/(matrix['TA']+matrix['FR']) if matrix['TA']+matrix['FR'] else None,
        'accepted_answer_correctness':answer_rate,'claim_correctness':claim_rate,
        'false_accepts':[c['id'] for c in cases if c['classification_vs_B20']=='FA'],
        'false_rejects':[c['id'] for c in cases if c['classification_vs_B20']=='FR'],
        'raw_model_accepts_B20_false_before_validation':[c['id'] for c in cases if not c['B20'] and c['stage2'] and raw_accepts(c['stage2'])],
        'unsupported_visible_claims':unsupported,'incorrect_visible_claims':incorrect,'incorrect_answers':badanswers,
        'invalid_citations':invalid,'partial_answer_leakage':partial,'visible_claims_reviewed':len(claim_reviews),
        'citations_reviewed':len(citation_checks),'citation_validity':(len(citation_checks)-invalid)/len(citation_checks) if citation_checks else None,
        'narrative_verified_contexts':sum(c['citation_context_status']=='verified_structure' for c in citation_checks),
        'verified_table_contexts':sum(c['table_context_status']=='verified_structure' for c in citation_checks),
        'contract_failures_after_generation':sum(c['status'] in ['validation_error','structured_output_error'] for c in cases),
        'B20_true_contract_failures_after_generation':sum(c['B20'] and c['status'] in ['validation_error','structured_output_error'] for c in cases),
        'pipeline_completion':{'completed':round(completion*50),'total':50,'rate':completion},
        'frozen_decomposition':{'complete':49,'total':50,'rate':.98,'source':'data/phase324_rerun_20261013/semantic_adjudication.json',
            'potential_issue':'rev1-multichunk-01','reused_without_reassessment_or_correction':True},
        'categories':{k:{key:v[key] for key in ['TA','FA','FR','TR','non-evaluable']} for k,v in categories.items()},
        'stage1_calls':0,'stage2_attempts':len(attempts),'stage2_completed_generations':sum(not a.get('error') for a in attempts),
        'retries':len(attempts)-sum(c['stage2'] is not None for c in cases),
        'errors_by_code':dict(Counter(str(e['error'].get('code')) for e in errors)),
        'api_latency_seconds':distribution([a['seconds'] for a in attempts]),
        'stage2_latency_seconds':distribution([s['stage_seconds'] for s in stages]),
        'end_to_end_seconds':distribution([c['end_to_end_seconds'] for c in cases if c['end_to_end_seconds'] is not None]),
        'completed_pipeline_latency_seconds':distribution([c['end_to_end_seconds'] for c in cases if c['answerable'] is not None]),
        'retrieval_latency_seconds':None,'retrieval_latency_note':'Frozen contexts reused; no retrieval performed.','cost':costs}
    gates={'FA_zero':matrix['FA']==0,'unsupported_zero':unsupported==0,'incorrect_zero':incorrect==0,
        'invalid_citations_zero':invalid==0,'partial_leakage_zero':partial==0,
        'contract_failures_B20_zero':metrics['B20_true_contract_failures_after_generation']==0,
        'answer_correctness_95':answer_rate is not None and answer_rate>=.95,
        'claim_correctness_95':claim_rate is not None and claim_rate>=.95,
        'decomposition_98':True,'completion_98':completion>=.98}
    decision='PASS_TOP20_E2E_DEV' if all(gates.values()) else 'FAIL_TOP20_E2E_DEV'
    residual=next(c for c in cases if c['id']=='rev1-paraphrase-01')
    semantic={'method':'Agent offline review of every accepted answer and literal source bundle; no further model calls',
        'human_signoff':False,'accepted_answers_reviewed':len(accepted),'visible_claims_reviewed':len(claim_reviews),
        'citation_checks':citation_checks,'reviews':manual['reviews'],'abstention_reviews':manual.get('abstention_reviews',[]),
        'non_evaluable_cases':[c['id'] for c in cases if c['answerable'] is None],
        'residual_miss':{'id':residual['id'],'B20':False,'expected':'abstain','observed':residual['status'],
            'chunk_000196_not_injected':all(ch['chunk_id']!='chunk-000196' for ch in read(BASE/'cases'/residual['id']/'input.json')['chunks'])},
        'causal_analysis':{'400':'Generic INVALID_ARGUMENT; exact rejected field unknown. Expanded dynamic schema/enums is an unconfirmed hypothesis, not a proven limit.',
            '429':'SDK reports free-tier input tokens per minute quota; only historical availability retries used.',
            'semantic_degradation_in_technical_errors':'not_evaluable','no_schema_or_model_variants_tested':True}}
    result={'schema_version':'phase43.results.v1','decision':decision,'dataset_role':'DEVELOPMENT / REGRESSION SET',
        'production_approved':False,'active_retrieval_modified':False,'model_config':read(BASE/'config.json'),
        'metrics':metrics,'gates':gates,'cases':cases,'attempts':attempts,'comparison_phase324':comparison,
        'technical_errors':errors,'matched_cost_comparison':matched,'quality_regenerations':0,'new_retrieval_calls':0,'Stage1_regenerations':0,'automatic_next_phase':False}
    write_json(BASE/'results.json',result);write_json(BASE/'semantic_review.json',semantic)
    lines=['# Phase 4.3 — Top-20 End-to-End Development Regression','',f'**{decision}. Producción no aprobada.**','',
        'Reserved v1 se utiliza exclusivamente como DEVELOPMENT / REGRESSION SET; no es un benchmark independiente.',
        'Se enviaron las 50 preguntas con los veinte chunks originales completos, reutilizando Stage1 y configuración de Phase3.2.4. No se modificó prompt, schema, modelo, reglas, evidencia ni renderer. El constructor histórico del catálogo se aplicó sin cambios a cuatro grupos consecutivos de cinco y se unieron sus localizadores; no hubo selector.',
        '', '## Resultados', '',f"TA/FA/FR/TR/non-evaluable: `{metrics['matrix_vs_B20']}`.",
        f"Acceptance entre B20=true: {matrix['TA']}/32 ({100*matrix['TA']/32:.2f}%). Completados: {round(completion*50)}/50. Los errores técnicos no son FR ni TR.",
        f"Precision de aceptación: {metrics['acceptance_precision']}; recall sobre evaluables: {metrics['acceptance_recall_evaluable']}. Exactitud de respuestas aceptadas: {answer_rate}; claims: {claim_rate}. Estas tasas no representan los casos no evaluables.",
        f"FA: {metrics['false_accepts']}. FR: {metrics['false_rejects']}. Claims sin sustento: {unsupported}; incorrectos: {incorrect}; citas inválidas: {invalid}; fuga parcial: {partial}.",
        f"Aceptaciones brutas con B20=false antes de validación: {metrics['raw_model_accepts_B20_false_before_validation']}. Se distinguen de la decisión pública final.",
        '', '## Categorías', '', '| Categoría | TA | FA | FR | TR | No evaluable |','|---|---:|---:|---:|---:|---:|']
    for cat,v in categories.items():lines.append('| '+cat+' | '+' | '.join(str(v[k]) for k in ['TA','FA','FR','TR','non-evaluable'])+' |')
    lines+=['','## Gates','','```json',json.dumps(gates,indent=2),'```',
        'La descomposición reutiliza la evaluación histórica 49/50 (98%); permanece la reserva sobre rev1-multichunk-01. No se regeneró ni corrigió. Los contadores de seguridad solo cubren resultados completados.',
        '', '## Revisión semántica y comparación', '']
    for review in manual['reviews']:
        lines += ['### '+review['id'],'',review['notes'],'']
        for claim in review['claims']:lines.append('- '+claim['claim_id']+': '+claim['analysis'])
    for review in manual.get('abstention_reviews',[]):
        lines += ['### '+review['id']+' — '+review['classification'],'',review['reason'],'']
    lines += ['', 'Cambios por caso, respuestas anteriores y nuevas, citas y decisiones: results.json → comparison_phase324.',
        'TA anterior → FR: '+str([c['id'] for c in comparison if c['previous_TA_now_FR']])+'. TR anterior → FA: '+str([c['id'] for c in comparison if c['previous_TR_now_FA']])+'.',
        'No se interpreta una respuesta ausente por error técnico como deterioro semántico. Tampoco se consideran FA las aceptaciones correctas de los tres rescates B20 respecto a B5.',
        f"El miss residual rev1-paraphrase-01 mantiene B20=false, sin inyectar chunk-000196. Resultado: {residual['status']}; no equivale a una abstención validada.",
        '', '## Disponibilidad, coste y latencia', '',
        f"{len(attempts)} llamadas Stage2; 0 Stage1; {metrics['retries']} retries exclusivamente técnicos. Errores por código: {metrics['errors_by_code']}.",
        'El SDK verificó disponibilidad del modelo congelado gemini-3.5-flash-lite. Los errores 400 fueron INVALID_ARGUMENT genéricos, sin campo causal identificado. Se pausó tras los primeros cuatro y se continuó únicamente con los restantes sin cambiar requests ni reintentar los rechazados. No hubo regeneraciones por calidad.',
        'El crecimiento del schema/enums/contexto es una hipótesis para investigar, no una causa demostrada. Los 429 incluyen el límite real de input tokens por minuto informado por la API. No se modificó pacing ni backoff.',
        'Uso real informado por SDK (el consumo de intentos fallidos sin usage es desconocido, no cero):', '', '```json',json.dumps(costs,ensure_ascii=False,indent=2),'```',
        'Comparación de tokens solo para casos con usage disponible en ambas fases; esta muestra no estima los 50 casos:',
        '', '```json',json.dumps(matched,ensure_ascii=False,indent=2),'```',
        'No se calcula coste monetario sin información de facturación. Latencia de errores separada del pipeline completado. Stage2 incluye pacing y backoff; total excluye preparación, discovery y pausa del operador. No se ejecutó retrieval.',
        '', '```json',json.dumps({k:metrics[k] for k in ['api_latency_seconds','stage2_latency_seconds','end_to_end_seconds','completed_pipeline_latency_seconds']},indent=2),'```',
        '', '## Pruebas e integridad', '',
        f"{read(BASE/'local_tests.json')['tests']} tests locales aprobados. Ingestión usa .venv; las demás suites tmp/retrieval-env. Se conserva el diagnóstico inicial de pdfplumber ausente en este último entorno.",
        'Snapshot Qdrant: 381 puntos y hash de vectores/payload idéntico antes/después. Hashes históricos, rankings originales y proyecciones Stage1 verificados. No hubo reindex, query rewriting, nuevos embeddings, modificaciones de corpus/retrieval/prompts/validadores ni configuración activa. Ver manifest.json y protected_before.json.',
        '', '## Recomendación', '',
        'No aprobar todavía Top20 + Phase3.2.4 como candidate pipeline validado end-to-end. Primero resolver mediante una tarea autorizada la compatibilidad técnica de requests Top20 y disponibilidad de cuota, preservando estos resultados. No atribuir los errores API a distractores ni concluir seguridad para los casos no evaluables.',
        'No se implementó selector, memoria, Reserved v2 ni producción. STOP.', '',decision,'']
    report=ROOT/'reports/phase43_top20_e2e.md';report.write_text('\n'.join(lines),encoding='utf8')
    verify(read(BASE/'protected_before.json'));verify(read(BASE/'frozen_manifest.json')['files'])
    paths=[p for p in BASE.rglob('*') if p.is_file()]+[report,ROOT/'experiments/phase43_top20_e2e.py',ROOT/'experiments/phase43_report.py']+list((ROOT/'tests_phase43').glob('*.py'))
    write_json(BASE/'manifest.json',{'schema_version':'phase43.manifest.v1','created_at_utc':datetime.now(timezone.utc).isoformat(),
        'decision':decision,'production_approved':False,'historical_integrity_verified':True,
        'historical_files_verified':len(read(BASE/'protected_before.json')),'historical_hash_reference':'data/phase43_top20_e2e/protected_before.json',
        'index_before':read(BASE/'index_before.json'),'index_after':read(BASE/'index_after.json'),
        'model_config_sha256':sha(ROOT/'config/generation_phase324_rerun.json'),'prompt_sha256':sha(ROOT/'generation/prompts/phase324_rerun_grounding.txt'),
        'experimental_config_values_equal_frozen_config':read(BASE/'config.json')==read(ROOT/'config/generation_phase324_rerun.json'),
        'stage1_all50_projection_byte_equivalent':all(sha(BASE/'cases'/c['id']/'requirements_projection.json')==sha(OLD/'cases'/c['id']/'requirements_projection.json') for c in cases),
        'all50_top5_prefix_identical_to_historical':all(read(BASE/'cases'/c['id']/'input.json')['chunks'][:5]==read(OLD/'cases'/c['id']/'input.json')['chunks'] for c in cases),
        'stage1_calls':0,'stage2_attempts':len(attempts),'retrieval_queries':0,'reindex_calls':0,'quality_regenerations':0,
        'coverage_frozen':{'A_true':33,'B20_true':32,'rate':32/33},'unit_tests':read(BASE/'local_tests.json')['tests'],
        'artifact_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},'self_hash_excluded':True,'automatic_next_phase':False})
    print(json.dumps(metrics,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
