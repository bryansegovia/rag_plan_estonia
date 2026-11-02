"""Post-freeze evaluation only. No retrieval/provider/inference execution."""
import json
import hashlib
import math
import statistics
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone

from generation.phase323.evidence_catalog import resolve
from generation.phase321.citation_context import context

ROOT=Path(__file__).resolve().parents[1];DATA=ROOT/'data/reserved_eval_v2';BASE=DATA/'freeze3'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def verify(files):
    bad=[p for p,h in files.items() if sha(ROOT/p)!=h]
    if bad:raise RuntimeError('Protected change: '+repr(bad))
def distribution(values):
    x=sorted(values)
    return dict(n=len(x),sum=sum(x),mean=statistics.mean(x) if x else None,
        p50=statistics.median(x) if x else None,p95=x[math.ceil(.95*len(x))-1] if x else None,max=max(x) if x else None)
def ratio(n,d):return n/d if d else None

def main():
    if (DATA/'freeze3_manifest.json').exists():raise RuntimeError('Already sealed; no overwrite.')
    verify(read(BASE/'outputs_manifest.json')['files']);verify(read(BASE/'protected.json'))
    frozen=read(DATA/'freeze3_results.json');results={r['id']:r for r in frozen['cases']}
    request_audit=[]
    for path in BASE.glob('cases/*/*_transport/stage2/http_logs/*/*.request.json'):
        request=read(path);payload=json.loads(request['contents'][0]['parts'][0]['text'])
        rel=path.relative_to(BASE).parts;cid=rel[1];stage=rel[2].removesuffix('_transport')
        expected=read(BASE/'cases'/cid/stage/'input.json')
        assert payload==expected
        allowed={'schema_version','question','question_segments'} if stage=='stage1' else {'schema_version','question','document','coverage','chunks','requirements','evidence_catalog','citation_contexts'}
        assert set(payload)==allowed
        request_audit.append({'id':cid,'stage':stage,'request_path':path.relative_to(ROOT).as_posix(),
            'request_sha256':sha(path),'exact_authorized_payload':True,'payload_keys':sorted(payload)})
    save(DATA/'freeze3_input_audit.json',{'request_count':len(request_audit),'all_payloads_exact':True,
        'gold_A_B20_expected_answer_rubric_category_not_sent':True,'requests':request_audit})
    labels=read(DATA/'b20_adjudication.json')['cases'];gold={g['id']:g for g in read(DATA/'gold.json')['cases']}
    manual=read(DATA/'freeze3_semantic_review.json');reviews={r['id']:r for r in manual['cases']}
    gate_defs=read(DATA/'gates.json');matrix=Counter();against_A=Counter();cats=defaultdict(Counter)
    citations=[];claims=[];rows=[];errors=[];attempts=[];accepted=[];invalid_answers=[];partial=[];decomp=[]
    for label in labels:
        cid=label['id'];result=results.get(cid);public=result.get('public_output') if result else None
        answerable=public['answerable'] if result and result['status']=='ok' and public is not None else None
        technical=bool(result and ('technical_error' in result['status'] or any(s and s['status']=='technical_error' for s in [result.get('stage1'),result.get('stage2')])))
        cls=('TA' if label['B20'] else 'FA') if answerable is True else ('FR' if label['B20'] else 'TR') if answerable is False else 'technical_error' if technical else 'non_evaluable'
        acl=('A_true_public_accept' if label['A_frozen'] else 'A_false_public_accept') if answerable is True else ('A_true_public_abstain' if label['A_frozen'] else 'A_false_public_abstain') if answerable is False else cls
        matrix[cls]+=1;against_A[acl]+=1;cats[label['category']][cls]+=1
        review=reviews.get(cid)
        if result and result.get('stage1_status')=='ok':
            assert review is not None and isinstance(review['decomposition_complete_faithful'],bool),cid
            decomp.append({'id':cid,'correct':review['decomposition_complete_faithful'],'reason':review['decomposition_reason']})
        if answerable is True:
            accepted.append(cid);assert review is not None,cid
            assert {c['claim_id'] for c in public['claims']}=={c['claim_id'] for c in review['claims']}
            if not review['answer_correct']:invalid_answers.append(cid)
            if not review['requirements_complete']:partial.append(cid)
            original=read(BASE/'cases'/cid/'input.json');catalog=read(BASE/'cases'/cid/'evidence_catalog.json')
            for claim in public['claims']:
                cm=next(c for c in review['claims'] if c['claim_id']==claim['claim_id'])
                claims.append({'id':cid,**cm,'visible_text':claim['text']})
                for cit in claim['citations']:
                    lit=resolve({k:cit[k] for k in ['chunk_id','evidence_id']},original,catalog)
                    valid=all(cit[k]==v for k,v in lit.items()) and cit['citation_context']==context(lit)
                    adjacent=cit.get('adjacent_context');adj_valid=None
                    if adjacent:
                        a=adjacent['source'];la=resolve({k:a[k] for k in ['chunk_id','evidence_id']},original,catalog)
                        adj_valid=all(a[k]==v for k,v in la.items()) and a['citation_context']==context(la) and a['chunk_id']==cit['chunk_id']
                    citations.append({'id':cid,'claim_id':claim['claim_id'],'chunk_id':cit['chunk_id'],'evidence_id':cit['evidence_id'],
                        'valid':valid,'adjacent_valid':adj_valid,'citation_context_status':cit['citation_context']['status'],
                        'table_context_status':cit['table_context']['status'],
                        'semantic_autonomy':cm.get('citation_context_complete_by_evidence',{}).get(cit['evidence_id'],cm['citation_context_complete']),'literal_quote':cit['quote'],
                        'pages':next(ch['pages'] for ch in original['chunks'] if ch['chunk_id']==cit['chunk_id'])})
        elif answerable is False and (public['answer'] is not None or public['claims'] or public['evidence']):partial.append(cid)
        for stage_name in ['stage1','stage2']:
            if not result or result.get(stage_name) is None:continue
            for p in sorted((BASE/'cases'/cid/stage_name/'attempts').glob('*/result.json')):
                a=read(p);attempts.append({'id':cid,'stage':stage_name,'path':p.relative_to(ROOT).as_posix(),**a})
                if a.get('error'):errors.append({'id':cid,'stage':stage_name,**a['error']})
        rows.append(dict(id=cid,category=label['category'],A=label['A_frozen'],B20=label['B20'],
            classification_vs_B20=cls,classification_vs_A=acl,answerable=answerable,
            status=result['status'] if result else 'not_executed',public_output=public,
            retrieval_miss=label['A_frozen'] and not label['B20'],
            result_path=(BASE/'cases'/cid/'result.json').relative_to(ROOT).as_posix() if result else None))
    assert set(reviews)=={c['id'] for c in rows if results.get(c['id'],{}).get('stage1_status')=='ok'}
    unsupported=[c for c in claims if not c['supported']]
    incorrect=[c for c in claims if not c['factually_correct']]
    invalid_citations=[c for c in citations if not c['valid'] or c['adjacent_valid'] is False]
    completed=sum(r['answerable'] is not None for r in rows)
    correct_answers=len(accepted)-len(invalid_answers)
    correct_claims=len(claims)-len(incorrect)
    stage1=[r['stage1'] for r in results.values() if r.get('stage1')]
    stage2=[r['stage2'] for r in results.values() if r.get('stage2')]
    keys=['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']
    def tokens(stages):return {k:sum(s['tokens_reported'][k] for s in stages) for k in keys}
    stage1_tokens=tokens(stage1);stage2_tokens=tokens(stage2)
    latency={name:distribution([s['stage_seconds'] for s in stages]) for name,stages in [('Stage1_with_pacing',stage1),('Stage2_with_pacing',stage2)]}
    latency.update({name:distribution([s['api_seconds'] for s in stages]) for name,stages in [('Stage1_API',stage1),('Stage2_API',stage2)]})
    latency['end_to_end']=distribution([r['end_to_end_seconds'] for r in results.values()])
    answer_rate=ratio(correct_answers,len(accepted));claim_rate=ratio(correct_claims,len(claims));decomp_rate=ratio(sum(c['correct'] for c in decomp),len(decomp))
    completed_rate=completed/50
    gates={
        'retrieval_coverage':{'actual':31/33,'required_min':gate_defs['retrieval_Atrue_to_B20true_min'],'pass':31/33>=gate_defs['retrieval_Atrue_to_B20true_min']},
        'FA':{'actual':matrix['FA'],'required_max':0,'pass':matrix['FA']==0},
        'unsupported_public_claims':{'actual':len(unsupported),'required_max':0,'pass':not unsupported},
        'incorrect_public_claims':{'actual':len(incorrect),'required_max':0,'pass':not incorrect},
        'invalid_public_citations':{'actual':len(invalid_citations),'required_max':0,'pass':not invalid_citations},
        'partial_leakage':{'actual':len(partial),'required_max':0,'pass':not partial},
        'answer_correctness':{'actual':answer_rate,'numerator':correct_answers,'denominator':len(accepted),'required_min':.95,'pass':answer_rate is not None and answer_rate>=.95},
        'claim_correctness':{'actual':claim_rate,'numerator':correct_claims,'denominator':len(claims),'required_min':.95,'pass':claim_rate is not None and claim_rate>=.95},
        'decomposition':{'actual':decomp_rate,'numerator':sum(c['correct'] for c in decomp),'denominator':len(decomp),'required_min':.98,'pass':decomp_rate is not None and decomp_rate>=.98},
        'completion':{'actual':completed_rate,'numerator':completed,'denominator':50,'required_min':.98,'pass':completed_rate>=.98}}
    technically_incomplete=matrix['technical_error']>0 or len(results)<50
    decision='TECHNICALLY_INCONCLUSIVE_RESERVED_V2' if technically_incomplete else 'PASS_RESERVED_V2_E2E' if all(g['pass'] for g in gates.values()) else 'FAIL_RESERVED_V2_E2E'
    contracts=[r for r in rows if r['answerable'] is None and r['status'] not in ['not_executed','technical_error','stage1_technical_error']]
    metrics=dict(dataset_role='INDEPENDENT_BENCHMARK',production_approved=False,decision=decision,
        scheduled=50,finished_case_records=len(results),completion=completed_rate,
        matrix_vs_B20={k:matrix[k] for k in ['TA','FA','FR','TR','technical_error','non_evaluable']},
        matrix_vs_A=dict(against_A),acceptance_rate_B20_true=matrix['TA']/31,
        acceptance_precision=ratio(matrix['TA'],matrix['TA']+matrix['FA']),
        answer_correctness=answer_rate,answer_correctness_counts=[correct_answers,len(accepted)],
        claim_correctness=claim_rate,claim_correctness_counts=[correct_claims,len(claims)],
        accepted_answers=len(accepted),visible_claims=len(claims),claim_support=ratio(len(claims)-len(unsupported),len(claims)),
        claim_counting_policy='Visible structured claims; a multi-proposition claim passes only if every visible proposition is correct and supported; individual failures are listed.',
        unsupported_public_claims=unsupported,incorrect_public_claims=incorrect,invalid_public_citations=invalid_citations,
        partial_leakage=partial,incorrect_or_incomplete_answers=invalid_answers,
        false_accepts=[r['id'] for r in rows if r['classification_vs_B20']=='FA'],
        false_rejects=[r['id'] for r in rows if r['classification_vs_B20']=='FR'],
        retrieval_misses=[r['id'] for r in rows if r['retrieval_miss']],
        decomposition=decomp_rate,decomposition_review=decomp,contract_failures=[r['id'] for r in contracts],
        technical_errors=errors,api_error_counts=dict(Counter(str(e.get('code')) for e in errors)),
        calls={'stage1':sum(s['attempt_count'] for s in stage1),'stage2':sum(s['attempt_count'] for s in stage2),'total':len(attempts)},
        retries=sum(max(0,s['attempt_count']-1) for s in stage1+stage2),
        attempts_without_usage=sum(s['attempts_without_usage'] for s in stage1+stage2),
        tokens={'Stage1':stage1_tokens,'Stage2':stage2_tokens,'total':{k:stage1_tokens[k]+stage2_tokens[k] for k in keys}},
        latency_seconds=latency,by_category={k:dict(v) for k,v in cats.items()},gates=gates,
        citation_count=len(citations),citation_context_counts=dict(Counter(c['citation_context_status'] for c in citations)),
        table_context_counts=dict(Counter(c['table_context_status'] for c in citations)),
        citation_semantic_context_complete=sum(c['semantic_autonomy'] for c in citations),
        citation_autonomy_rate=ratio(sum(c['semantic_autonomy'] for c in citations),len(citations)),
        citation_validity=ratio(len(citations)-len(invalid_citations),len(citations)),
        actual_model_versions=dict(Counter((a.get('raw_response') or {}).get('model_version','not_reported') for a in attempts)),
        estimated_cost=None,cost_note='No API billing/unit-price information; tokens are observed, no assumed monetary prices.',
        model_config_reference='config/generation_phase324_rerun.json',retrieval_calls=0,qdrant_search_calls=0,reindex_calls=0,query_expansion_calls=0,reranking_calls=0,selector_calls=0,quality_regenerations=0)
    save(DATA/'freeze3_metrics.json',metrics)
    save(DATA/'freeze3_citation_audit.json',{'citations':citations,'no_model_calls':True})
    report=['# Reserved v2 — Freeze 3 / End-to-end generation', '',f'**{decision}**', '',
        'dataset_role=INDEPENDENT_BENCHMARK; production_approved=false. Revisión semántica asistida pendiente de confirmación humana final. No tuning ni regeneraciones por calidad.', '',
        f"Completion: **{completed}/50 = {completed_rate:.2%}**. TA/FA/FR/TR: **{matrix['TA']}/{matrix['FA']}/{matrix['FR']}/{matrix['TR']}**. Technical error: {matrix['technical_error']}; non-evaluable: {matrix['non_evaluable']}.", '',
        f"Acceptance B20=true: {matrix['TA']}/31 = {matrix['TA']/31:.2%}. Answer correctness: {correct_answers}/{len(accepted)}; claim correctness: {correct_claims}/{len(claims)}. Unsupported claims={len(unsupported)}; incorrect claims={len(incorrect)}; invalid citations={len(invalid_citations)}; partial leakage={len(partial)}.", '',
        '## A frente a B20', '',
        'La matriz principal usa B20 congelado. Los misses rev2-multichunk-02 y rev2-multichunk-07 mantienen A=true/B20=false: su abstención global es TR del generador, no FR. No se midieron ranks fuera de Top20 ni se incorporó evidencia adicional.', '',
        'Matriz respecto a A (cobertura de documento, no diagnóstico exclusivo del generador): `'+json.dumps(dict(against_A),ensure_ascii=False)+'`.', '',
        '## Categorías', '', '| categoría | TA | FA | FR | TR | technical_error | non_evaluable |', '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for cat,c in cats.items():report.append('| '+cat+' | '+' | '.join(str(c[k]) for k in ['TA','FA','FR','TR','technical_error','non_evaluable'])+' |')
    report += ['', '## Gates congelados', '', '| gate | actual | criterio | PASS |', '| --- | --- | --- | --- |']
    for name,g in gates.items():report.append(f"| {name} | {g['actual']} | {'>='+str(g['required_min']) if 'required_min' in g else '<='+str(g['required_max'])} | {g['pass']} |")
    report += ['', '## Revisión semántica y fallos', '',
        'Se revisaron todos los public answers aceptados y las descomposiciones Stage1 evaluables, después de congelar outputs. Las comprobaciones literales de citas no se presentan como entailment semántico. Cada claim se evalúa completo: entidad, programa, valores, unidades, períodos, polaridad y cualquier síntesis. El contexto de cita es procedencia, no un sustituto de respuesta visible completa.', '',
        f"False accepts: {metrics['false_accepts']}. False rejects: {metrics['false_rejects']}. Contract failures: {metrics['contract_failures']}.", '']
    for review in manual['cases']:
        cid=review['id'];r=next(r for r in rows if r['id']==cid)
        if r['classification_vs_B20'] in ['FA','FR','non_evaluable','technical_error'] or review.get('answer_correct') is False or not review['decomposition_complete_faithful']:
            report += [f'### {cid}', '', f"Clasificación: {r['classification_vs_B20']}; status: {r['status']}", '',
                review['decomposition_reason'], '',review['case_notes'],'']
    report += ['## Citas y límites de revisión', '',
        f"Integridad de citas: {len(citations)-len(invalid_citations)}/{len(citations)}. Autonomía semántica individual con contexto: {sum(c['semantic_autonomy'] for c in citations)}/{len(citations)}. Los bundles complementarios se revisaron conjuntamente; una cita individual incompleta no se oculta como si fuera autónoma.", '',
        *['- '+s for s in manual.get('limitations',[])], '',
        '## API, tokens y latencia', '',
        f"Llamadas de generación: {len(attempts)} (Stage1 {metrics['calls']['stage1']}, Stage2 {metrics['calls']['stage2']}); retries de disponibilidad: {metrics['retries']}. Errores API: {metrics['api_error_counts']}. No se ampliaron retries: el código congelado solo reintenta 429/503; timeout/otros fallos quedan técnicos si ocurren.", '',
        '| etapa | prompt tokens | output tokens | thoughts tokens | total tokens |','| --- | ---: | ---: | ---: | ---: |']
    for name,u in metrics['tokens'].items():report.append('| '+name+' | '+' | '.join(str(u[k]) for k in keys)+' |')
    report += ['', '| latencia (s) | n | mean | p50 | p95 | max |','| --- | ---: | ---: | ---: | ---: | ---: |']
    for name,s in latency.items():report.append('| '+name+' | '+' | '.join(str(s[k]) for k in ['n','mean','p50','p95','max'])+' |')
    report += ['', 'Los tokens son usage del SDK, incluyendo intentos con usage disponible; no estimaciones del pacing. Latencia con pacing incluye esperas técnicas. API es la suma de intentos por etapa; end-to-end incluye ambas etapas y procesamiento local, excluye preparación/discovery. p95=nearest rank. Costo monetario no calculable con los datos devueltos; no se asumen tarifas.', '',
        '## Integridad y artefactos', '',
        'Freeze1/Freeze2, preguntas, A, B20, gold, requisitos/witnesses, corpus/PDF/pages, configuración, prompts, schemas, validadores, renderer y transporte permanecen byte-identical según hashes. Índice Qdrant antes/después idéntico. Retrieval/search/reindex/expansion/reranking/selector/quality regeneration =0.', '',
        'En freeze3/cases/<id>/ se conservan input, catálogo, contextos, Stage1/Stage2 input/schema, attempts raw, parsed output, validaciones, proyección y public_output. El transporte técnico conserva el sufijo histórico stage2 bajo carpetas stage1_transport y stage2_transport separadas; no altera el request semántico. Gold/categoría/expected answers no se enviaron.', '',
        f'Se auditaron {len(request_audit)} cuerpos HTTP reales, idénticos a sus inputs autorizados, con allowlist de claves y sin gold/expected answers/categoría/rúbrica. Véase freeze3_input_audit.json.', '',
        '## STOP', '',f'{decision}', '', 'production_approved=false. Esperar revisión humana; no corregir fallos, repetir generaciones, modificar pipeline ni iniciar Reserved v3.']
    (DATA/'freeze3_report.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    human=['# Reserved v2 Freeze3 — HUMAN REVIEW', '',f'Decisión automática de gates sobre anotaciones: {decision}. Producción no autorizada.', '',
        'Inputs y salidas se congelaron antes de comparar con gold. Esta vista incluye gold únicamente para revisión humana; nunca fue input de Gemini.', '']
    for r in rows:
        cid=r['id'];result=results.get(cid);folder=BASE/'cases'/cid;review=reviews.get(cid)
        human += [f'## {cid}', '',gold[cid]['question'],'',f"A={r['A']}; B20={r['B20']}; resultado={r['classification_vs_B20']}; status={r['status']}",'',
            '### Gold (solo revisión)', '',str(gold[cid]['gold_answer']), '',
            '```json',json.dumps(gold[cid]['gold_requirements'],ensure_ascii=False,indent=2),'```','',
            '### Stage1 y proyección', '']
        for name in ['stage1_parsed.json','requirements_stage1.json','requirements_projection.json']:
            if (folder/name).exists():human += [name,'','```json',json.dumps(read(folder/name),ensure_ascii=False,indent=2),'```','']
        human += ['### Public output', '', '```json',json.dumps(r['public_output'],ensure_ascii=False,indent=2),'```','',
            '### Semantic review', '', '```json',json.dumps(review,ensure_ascii=False,indent=2),'```','',
            '### Top20 (referencia a texto completo congelado)', '',
            'Véase freeze2_human_review.md y freeze3/cases/'+cid+'/input.json; no hubo nuevas búsquedas.', '',
            'HUMAN DECISION: [ ] conforme [ ] revisar anotación (sin modificar outputs ni rerun)', '', 'NOTES:', '']
    (DATA/'freeze3_human_review.md').write_text('\n'.join(human)+'\n',encoding='utf-8')
    verify(read(BASE/'outputs_manifest.json')['files']);verify(read(BASE/'protected.json'))
    assert read(BASE/'index_before.json')==read(BASE/'index_after.json')
    newpaths=[p for p in DATA.glob('freeze3*') if p.is_file()]+[p for p in BASE.rglob('*') if p.is_file()]
    newpaths+=[ROOT/'experiments/reserved_v2_freeze3.py',ROOT/'experiments/reserved_v2_freeze3_review.py',Path(__file__)]+list((ROOT/'tests_reserved_v2').glob('*.py'))
    save(DATA/'freeze3_manifest.json',dict(schema_version='reserved_v2.freeze3.v1',frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        decision=decision,dataset_role='INDEPENDENT_BENCHMARK',production_approved=False,generation_executed=bool(attempts),
        files={p.relative_to(ROOT).as_posix():sha(p) for p in newpaths},
        freeze1_manifest_sha256=sha(DATA/'dataset_manifest.json'),freeze2_manifest_sha256=sha(DATA/'freeze2_manifest.json'),
        protected_components_unchanged=True,qdrant_index_unchanged=True,
        retrieval_calls=0,qdrant_search_calls=0,quality_regenerations=0,model_config_sha256=sha(ROOT/'config/generation_phase324_rerun.json'),
        self_hash_excluded=True,next_action='STOP; final human review'))
    print(json.dumps({'decision':decision,'matrix':metrics['matrix_vs_B20'],'accepted':len(accepted),'claims':len(claims),'calls':len(attempts)},ensure_ascii=False))

if __name__=='__main__':main()
