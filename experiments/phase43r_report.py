"""Offline final analysis of recovered outputs; never generates or tunes."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json

from experiments.phase43r_technical import BASE, ORIGINAL, ROOT, PROMPT, read, sha, verify, verify_history
from experiments.phase43r_inspect import current_cases
from experiments.phase43_report import distribution, raw_accepts
from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context
from retrieval.core import write_json


def main():
    if (BASE/'manifest.json').exists():raise RuntimeError('Final results already frozen')
    verify_history();verify(read(BASE/'frozen_manifest.json')['files'])
    rows=current_cases();by_id={c['id']:c for c in rows}
    manual=read(BASE/'manual_review.json');reviews={r['id']:r for r in manual['reviews']}
    accepted=[c for c in rows if (c.get('public_output') or {}).get('answerable') is True]
    assert set(reviews)=={c['id'] for c in accepted},'Every accepted response needs explicit review'
    matrix=Counter();categories=defaultdict(Counter);citations=[];cases=[];comparisons=[]
    prior={c['id']:c for c in read(ROOT/'data/phase324_rerun_20261013/regression_outputs.json')['cases'] if c['id'].startswith('rev1-')}
    B5={c['id']:c['B5_frozen'] for c in read(ROOT/'data/phase41_retrieval_expansion/b10_b20_adjudication.json')['cases']}
    for label in read(BASE/'cases.json')['cases']:
        cid=label['id'];c=by_id.get(cid);output=c.get('public_output') if c else None
        answerable=output['answerable'] if c and c['status']=='ok' and output else None
        classification=('TA' if label['B20'] else 'FA') if answerable else ('FR' if label['B20'] else 'TR') if answerable is False else 'non-evaluable'
        matrix[classification]+=1;categories[label['category']][classification]+=1
        source=ORIGINAL/'cases'/cid
        cases.append({**label,'classification_vs_B20':classification,'answerable':answerable,'result':c,
            'input_path':(source/'stage2_payload.json').relative_to(ROOT).as_posix(),'input_sha256':sha(source/'stage2_payload.json'),
            'full_contract_path':(source/'stage2/schema.json').relative_to(ROOT).as_posix(),
            'full_contract_sha256':sha(source/'stage2/schema.json')})
        old=prior[cid]
        old_evidence=(old['public_output'] or {}).get('evidence',[])
        new_evidence=(output or {}).get('evidence',[])
        old_top5={ch['chunk_id'] for ch in read(source/'input.json')['chunks'][:5]}
        comparisons.append({'id':cid,'B5':B5[cid],'B20':label['B20'],'old_answerable':old['answerable'],
            'new_answerable':answerable,'classification_vs_B20':classification,
            'previous_TA_now_FR':B5[cid] and old['answerable'] is True and classification=='FR',
            'previous_TR_now_FA':not B5[cid] and old['answerable'] is False and classification=='FA',
            'legitimate_B20_rescue':not B5[cid] and label['B20'] and classification=='TA',
            'old_public_output':old['public_output'],'new_public_output':output,
            'old_cited_chunk_ids':old_evidence,'new_cited_chunk_ids':new_evidence,
            'citation_chunk_set_changed':set(old_evidence)!=set(new_evidence) if answerable is not None else None,
            'cited_chunks_outside_original_Top5':[x for x in new_evidence if x not in old_top5],
            'old_stage2_input_tokens':old['stages']['stage2']['tokens_reported']['prompt_token_count'],
            'new_stage2_input_tokens':c['stage2']['tokens_reported']['prompt_token_count'] if c else None})
        if answerable:
            review=reviews[cid]
            assert {x['claim_id'] for x in review['claims']}=={x['claim_id'] for x in output['claims']}
            original=read(source/'input.json');catalog=read(source/'evidence_catalog.json')
            for claim in output['claims']:
                for citation in claim['citations']:
                    rr=resolve({k:citation[k] for k in ['chunk_id','evidence_id']},original,catalog)
                    ok=all(citation[k]==v for k,v in rr.items()) and citation['citation_context']==context(rr)
                    adj=citation.get('adjacent_context');adj_ok=None
                    if adj:
                        a=adj['source'];ar=resolve({k:a[k] for k in ['chunk_id','evidence_id']},original,catalog)
                        adj_ok=all(a[k]==v for k,v in ar.items()) and a['citation_context']==context(ar) and a['chunk_id']==citation['chunk_id']
                    citations.append({'id':cid,'claim_id':claim['claim_id'],'chunk_id':citation['chunk_id'],
                        'evidence_id':citation['evidence_id'],'valid':ok,'adjacent_valid':adj_ok,
                        'citation_context_status':citation['citation_context']['status'],'table_context_status':citation['table_context']['status']})
    claim_reviews=[c for r in reviews.values() for c in r['claims']]
    unsupported=[{'id':r['id'],**c} for r in reviews.values() for c in r['claims'] if not c['supported']]
    incorrect=[{'id':r['id'],**c} for r in reviews.values() for c in r['claims'] if not c['factually_correct']]
    bad_answers=[r['id'] for r in reviews.values() if not r['answer_correct']]
    partial=[r['id'] for r in reviews.values() if not r['requirements_complete']]
    invalid=[c for c in citations if not c['valid'] or c['adjacent_valid'] is False]
    diagnostic=[{'case_id':p.parents[1].name,'variant':p.parent.name,'path':p.relative_to(ROOT).as_posix(),**read(p)} for p in sorted((BASE/'diagnosis').glob('*/*/result.json'))]
    bulk=[{'case_id':p.parents[3].name,'path':p.relative_to(ROOT).as_posix(),**read(p)} for p in sorted((BASE/'cases').glob('*/stage2/attempts/*/result.json'))]
    attempts=diagnostic+bulk
    errors=[a for a in attempts if a.get('error')]
    reused=[c for c in rows if c.get('recovery_origin')=='reused_original_success']
    recovered=[c for c in rows if c.get('recovery_origin')!='reused_original_success' and c['status']=='ok']
    technically_recovered=[c for c in rows if c.get('recovery_origin')!='reused_original_success' and c['status']!='technical_error' and c.get('stage2',{}).get('finish_reason')=='STOP']
    logical_stages=[c['stage2'] for c in rows if c.get('stage2')]
    new_stages=[c['stage2'] for c in rows if c.get('stage2') and c.get('recovery_origin')!='reused_original_success']
    token_keys=['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']
    def usage_metrics(usages):
        return {'count_with_usage':len(usages),'distributions':{k:distribution([u.get(k,0) or 0 for u in usages]) for k in token_keys},
            'reported_totals':{k:sum(u.get(k,0) or 0 for u in usages) for k in token_keys}}
    cohort_usage=usage_metrics([s['tokens_reported'] for s in logical_stages])
    new_usage=usage_metrics([a['usage'] for a in attempts if a.get('usage')])
    completion=sum(c['answerable'] is not None for c in cases)/50
    answer_correctness=(len(accepted)-len(bad_answers))/len(accepted) if accepted else None
    claim_correctness=(len(claim_reviews)-len(incorrect))/len(claim_reviews) if claim_reviews else None
    Btrue_contract=[c['id'] for c in cases if c['B20'] and c['result'] and c['result']['status'] in ['validation_error','structured_output_error']]
    metrics={'cases':50,'matrix_vs_B20':{k:matrix[k] for k in ['TA','FA','FR','TR','non-evaluable']},
        'acceptance_B20_true':{'accepted':matrix['TA'],'total':32,'rate':matrix['TA']/32},
        'acceptance_precision':matrix['TA']/(matrix['TA']+matrix['FA']) if accepted else None,
        'acceptance_recall_evaluable':matrix['TA']/(matrix['TA']+matrix['FR']) if matrix['TA']+matrix['FR'] else None,
        'false_accepts':[c['id'] for c in cases if c['classification_vs_B20']=='FA'],
        'false_rejects':[c['id'] for c in cases if c['classification_vs_B20']=='FR'],
        'unsupported_visible_claims':len(unsupported),'incorrect_visible_claims':len(incorrect),'invalid_citations':len(invalid),
        'partial_leakage':len(partial),'answer_correctness':answer_correctness,'claim_correctness':claim_correctness,
        'accepted_answers_reviewed':len(accepted),'visible_claims_reviewed':len(claim_reviews),'citations_reviewed':len(citations),
        'contract_failures':[c['id'] for c in cases if c['result'] and c['result']['status'] in ['validation_error','structured_output_error']],
        'contract_failures_B20_true':Btrue_contract,'decomposition':{'complete':49,'total':50,'rate':.98,
            'source':'data/phase324_rerun_20261013/semantic_adjudication.json','potential_issue':'rev1-multichunk-01','reused_without_correction':True},
        'pipeline_completion':{'completed':round(50*completion),'total':50,'rate':completion},
        'technical_generation_completion':{'completed':sum(c.get('stage2',{}).get('finish_reason')=='STOP' for c in rows),'total':50},
        'categories':{k:{x:v[x] for x in ['TA','FA','FR','TR','non-evaluable']} for k,v in categories.items()},
        'reused_Phase43_outputs':len(reused),'recovered_cases':len(technically_recovered),
        'recovered_validated_cases':len(recovered),'recovered_ids':[c['id'] for c in technically_recovered],
        'blocked_raw_citation_errors':[{'id':c['id'],'errors':c['result']['stage2'].get('validation',{}).get('errors')} for c in cases if c['result'] and c['result']['status']=='validation_error' and any('locator' in e or 'identifier' in e for e in c['result']['stage2'].get('validation',{}).get('errors',[]))],
        'stage1_calls':0,'new_generation_requests':len(attempts),'diagnostic_requests':len(diagnostic),'bulk_requests':len(bulk),
        'diagnostic_completed_outputs_reused':sum(c.get('recovery_origin')=='first_completed_technical_diagnostic' for c in rows),
        'availability_retries':len(bulk)-len({a['case_id'] for a in bulk}),
        'new_API_errors_by_code':dict(Counter(str(a['error'].get('code')) for a in errors)),
        'bulk_API_errors_by_code':dict(Counter(str(a['error'].get('code')) for a in bulk if a.get('error'))),
        'reported_new_model_versions':dict(Counter(str((a.get('raw_response') or {}).get('model_version')) for a in attempts if a.get('raw_response'))),
        'comparison_strata':{
            name:dict(Counter(c['classification_vs_B20'] for c in comparisons if predicate(c)))
            for name,predicate in [
                ('B5_true_common_29',lambda c:c['B5']),
                ('B5_false_B20_true_three_rescues',lambda c:not c['B5'] and c['B20']),
                ('B5_false_B20_false_18',lambda c:not c['B5'] and not c['B20'])]},
        'cost':{'logical_cohort_50':cohort_usage,'new_Phase43R_requests_only':new_usage,
            'new_attempts_without_usage':sum(not a.get('usage') for a in attempts),'monetary_cost':None,
            'note':'Actual SDK usage only. Reused six outputs were not billed again. Errors without usage have unknown consumption, not zero. No assumed prices.'},
        'latency_seconds':{'logical_cohort_stage2':distribution([s['stage_seconds'] for s in logical_stages]),
            'new_completed_case_stage2':distribution([s['stage_seconds'] for s in new_stages]),
            'new_request_API':distribution([a['seconds'] for a in attempts]),
            'new_completed_API':distribution([a['seconds'] for a in attempts if not a.get('error')]),
            'logical_cohort_end_to_end':distribution([c['end_to_end_seconds'] for c in rows]),
            'note':'Stage2 includes pacing/backoff. Six historical measurements reused; diagnostic reuse has API+local postprocess timing, not investigative/operator/discovery delay. No retrieval calls.'}}
    gates={'FA_zero':matrix['FA']==0,'unsupported_zero':not unsupported,'incorrect_zero':not incorrect,
        'invalid_citations_zero':not invalid,'partial_leakage_zero':not partial,'contract_failures_B20_zero':not Btrue_contract,
        'answer_correctness_95':answer_correctness is not None and answer_correctness>=.95,
        'claim_correctness_95':claim_correctness is not None and claim_correctness>=.95,'decomposition_98':True,'completion_98':completion>=.98}
    decision='PASS_TOP20_E2E_DEV' if all(gates.values()) else 'FAIL_TOP20_E2E_DEV'
    if len(rows)<50 or any(c['status']=='technical_error' for c in rows):decision='INCOMPLETE_TECHNICAL_RECOVERY'
    output={'schema_version':'phase43r.results.v1','decision':decision,'production_approved':False,
        'dataset_role':'DEVELOPMENT / REGRESSION SET','metrics':metrics,'gates':gates,'cases':cases,'new_attempts':attempts,
        'comparison_phase324':comparisons,'frozen_Phase43_outputs_modified':False,'new_retrieval_calls':0,
        'semantic_components_modified':False,'wire_schema_ID_membership_delegated_to_exact_original_local_enums':True,'quality_regenerations':0}
    semantic={'method':manual['method'],'human_signoff':False,'reviews':manual['reviews'],
        'abstention_reviews':manual.get('abstention_reviews',[]),'citation_checks':citations,
        'unsupported_claims':unsupported,'incorrect_claims':incorrect,'incorrect_answers':bad_answers,'partial_answers':partial,'invalid_citations':invalid,
        'new_raw_accepts_B20_false_before_validation':[c['id'] for c in cases if not c['B20'] and c['result'] and raw_accepts(c['result']['stage2'])]}
    write_json(BASE/'results.json',output);write_json(BASE/'metrics.json',metrics);write_json(BASE/'semantic_review.json',semantic)
    lines=['# Phase 4.3R — Top-20 Technical Recovery','',f'**{decision}**. Producción no aprobada.','',
        'Reserved v1 permanece DEVELOPMENT / REGRESSION SET; no es independiente. Se mantienen PDF, corpus, chunks, Qdrant, embeddings, Top20, Stage1, preguntas, A/B20, prompt, modelo, temperatura, política de abstención, validador semántico y renderer.',
        '', '## Causa del 400 y corrección técnica', '',
        'Ver [diagnóstico](phase43r_400_diagnosis.md). Controles original400 → factored400 → partitioned400 → delegated IDs200 → original400 aislaron la representación de enums dinámicos de IDs en responseJsonSchema. El request exitoso tuvo exactamente los mismos138904 bytes HTTP; payload/prompt/configuración parseados idénticos excepto schema. No se afirma un máximo interno desconocido.',
        'Solo se desplaza la pertenencia exacta de chunk_id/evidence_id/source_evidence_id del grammar remoto a una comprobación local previa a cualquier normalización. El contrato efectivo conserva los enums originales. El wire-schema por sí solo admite más strings, pero ninguna salida con IDs adicionales puede pasar el contrato local. Campos, tipos, required, estados, polaridad y validador congelado no cambian.',
        '', '## Resultados y gates', '',f"Matriz: `{metrics['matrix_vs_B20']}`.",
        f"Completion: {round(50*completion)}/50. Acceptance B20=true: {matrix['TA']}/32 = {100*matrix['TA']/32:.2f}%.",
        f"Precision: {metrics['acceptance_precision']}; recall evaluable: {metrics['acceptance_recall_evaluable']}. Respuestas correctas: {answer_correctness}; claims correctos: {claim_correctness}.",
        f"FA: {metrics['false_accepts']}. FR: {metrics['false_rejects']}. Contract failures: {metrics['contract_failures']}.",
        f"Sin sustento: {len(unsupported)}; claims incorrectos: {len(incorrect)}; citas inválidas: {len(invalid)}; fuga parcial: {len(partial)}.",
        'Descomposición49/50(98%) reutiliza el juicio congelado, incluida la reserva sobre multichunk-01; no se corrigió ni regeneró.',
        '', '```json',json.dumps(gates,indent=2),'```','', '| Categoría | TA | FA | FR | TR | NE |','|---|---:|---:|---:|---:|---:|']
    for cat,count in categories.items():lines.append('| '+cat+' | '+' | '.join(str(count[k]) for k in ['TA','FA','FR','TR','non-evaluable'])+' |')
    lines+=['','## Recuperación y disponibilidad','',
        f"Outputs originales reutilizados: {len(reused)}. Casos recuperados técnicamente: {len(technically_recovered)}; validados: {len(recovered)}. Stage1 calls=0. Requests nuevos={len(attempts)}: diagnóstico={len(diagnostic)}, bulk={len(bulk)}. Retries disponibilidad={metrics['availability_retries']}.",
        f"Generaciones técnicamente completas: {metrics['technical_generation_completion']}. Los fallos contractuales tras una generación completa no son erroresAPI ni abstenciones semánticas, y no se regeneran por calidad. Problemas brutos de citas/IDs bloqueados: {metrics['blocked_raw_citation_errors']}.",
        f"Errores nuevos: {metrics['new_API_errors_by_code']}; errores del bulk: {metrics['bulk_API_errors_by_code']}. Los cuatro400 diagnósticos son controles, no outputs RAG ni abstenciones.",
        'Se reservó conservadoramente presupuesto de entrada de200000tokens estimados por65segundos frente al límite observado250000/minuto. La estimación de pacing no se reporta como uso real. Se mantuvo backoff histórico exclusivamente429/503. No se regeneró ningún output completado por su calidad.',
        '', '## Comparación Phase3.2.4', '',
        'Referencia Top5: TA26/FA0/FR3/TR21. La mejora de cobertura B20 se evalúa por separado de calidad de generación.',
        'Estratos comparables: '+json.dumps(metrics['comparison_strata'],ensure_ascii=False)+'.',
        'TA anterior→FR: '+str([c['id'] for c in comparisons if c['previous_TA_now_FR']])+'. TR anterior→FA: '+str([c['id'] for c in comparisons if c['previous_TR_now_FA']])+'.',
        'Rescates B20 aceptados correctamente: '+str([c['id'] for c in comparisons if c['legitimate_B20_rescue']])+'.',
        'Los outputs completos anteriores/nuevos y cambios de citas/decisión se conservan en results.json. No se atribuye un cambio automáticamente a distractores. El wire-schema corregido cambia el enforcement remoto de IDs, limitación de comparabilidad técnica explícita.',
        'Casos con cambio de chunks citados: '+str([c['id'] for c in comparisons if c['citation_chunk_set_changed']])+'. Las afirmaciones adicionales se revisan contra sus fuentes; una fuente fuera delTop5 anterior no se considera por sí misma un distractor ni un error.',
        '', '## Revisión semántica completa', '']
    for r in manual['reviews']:
        lines+=['### '+r['id'],'',r['notes'],'']
        for claim in r['claims']:lines+=['- '+claim['claim_id']+': '+claim['analysis']]
    for r in manual.get('abstention_reviews',[]):lines+=['### '+r['id']+' — '+r.get('classification','review'),'',r['reason'],'']
    lines+=['','## Tokens y latencia','', 'Uso real SDK; seis outputs reutilizados no generan llamadas nuevas. Consumo de errores sin usage y coste monetario desconocidos. No se asumen precios.',
        '', '```json',json.dumps(metrics['cost'],ensure_ascii=False,indent=2),'```','', '```json',json.dumps(metrics['latency_seconds'],ensure_ascii=False,indent=2),'```',
        '', '## Integridad y pruebas', '',f"{read(BASE/'local_tests.json')['tests']} pruebas locales aprobadas. Hashes históricos y frozen_manifest verificados antes/después. Índice381puntos sin cambios; no hubo búsquedas, reindex ni cambios en configuración activa.",
        'Los seis resultados Phase4.3 reutilizados conservan exactamente su public_output. Artefactos históricos nunca sobrescritos. Las respuestas diagnósticas y las trazas HTTP se guardan sin credenciales.',
        '', '## Decisión y STOP', '',
        'Aplicar exactamente los gates originales; cualquier fallo semántico se conserva y documenta sin optimizarlo. Este resultado no aprueba producción. No se crea Reserved v2, selector ni una siguiente fase automáticamente.',
        '',decision,'']
    report=ROOT/'reports/phase43r_top20_recovery.md';report.write_text('\n'.join(lines),encoding='utf8')
    verify_history();verify(read(BASE/'frozen_manifest.json')['files'])
    if read(BASE/'index_before.json')!=read(BASE/'index_after.json'):raise RuntimeError('Index changed')
    files=[p for p in BASE.rglob('*') if p.is_file()]+[report,ROOT/'reports/phase43r_400_diagnosis.md']+list((ROOT/'experiments').glob('phase43r_*.py'))+list((ROOT/'tests_phase43r').glob('*.py'))
    write_json(BASE/'manifest.json',{'schema_version':'phase43r.manifest.v1','created_at_utc':datetime.now(timezone.utc).isoformat(),
        'decision':decision,'production_approved':False,'historical_integrity_verified':True,'historical_files_verified':len(read(BASE/'protected.json')),
        'historical_hash_reference':(BASE/'protected.json').relative_to(ROOT).as_posix(),
        'reused_six_public_outputs_exact':all(c['public_output']==read(ORIGINAL/'cases'/c['id']/'result.json')['public_output'] for c in reused),
        'all_new_model_inputs_match_frozen_inputs':all(sha(p)==sha(ORIGINAL/'cases'/p.parents[1].name/'stage2_payload.json') for p in (BASE/'cases').glob('*/stage2/input.json') if '--technical-' not in p.parents[1].name),
        'index_before':read(BASE/'index_before.json'),'index_after':read(BASE/'index_after.json'),
        'semantic_configuration_source_sha256':sha(ORIGINAL/'config.json'),'system_prompt_sha256':sha(PROMPT),
        'stage1_calls':0,'retrieval_calls':0,'reindex_calls':0,'quality_regenerations':0,'new_requests':len(attempts),
        'artifact_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in files},'self_hash_excluded':True,'automatic_next_phase':False})
    print(json.dumps({k:metrics[k] for k in ['matrix_vs_B20','acceptance_B20_true','pipeline_completion','false_accepts','false_rejects','recovered_cases','new_API_errors_by_code']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
