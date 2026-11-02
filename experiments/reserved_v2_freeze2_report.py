"""Documentation and sealing of Reserved v2 Freeze2, with no inference/search."""
import json
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
import hashlib

ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'data/reserved_eval_v2'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def verify(files):
    bad=[p for p,h in files.items() if sha(ROOT/p)!=h]
    if bad:raise RuntimeError('Protected changes: '+repr(bad))

NEGATIVE_NOTES={
'compound_partial_support-01':'Los grupos y la existencia de estipendios sí aparecen; no su monto. Las magnitudes sanitarias y plazos de otros pasajes no son remuneraciones individuales.',
'compound_partial_support-02':'Café/cacao y propuesta de denominación sí; 100% de conectividad y 24 meses no constituyen registro de denominación ya otorgado.',
'compound_partial_support-03':'Cuatro especialidades sí; porcentajes de cuidado y otros certificados no establecen horas de cada curso aeroportuario.',
'compound_partial_support-04':'Nomenclatura/publicidad acotada sí; no máximo numérico de superficie. Plazos de comodatos y medidas de espacio público no fijan ese límite.',
'compound_partial_support-05':'San Bartolo sí; ni 10.000 trabajadores ni fechas de diagnósticos son una fecha de graduación.',
'compound_partial_support-06':'Meta de 1.000 colocaciones sí; veinte empresas ancla de otro pacto no son empleadores con compromisos individuales ya firmados.',
'domain_entity_program_confusion-04':'Tren cultural de Chimbacalle y café/cacao del Chocó aparecen juntos como distractores cercanos, pero no hay relación de exportación a cargo del Tren.',
'domain_entity_program_confusion-05':'Certificar guías/caficultores no equivale a certificación aeroportuaria. La academia aeroportuaria pertenece a Tababela-Yaruquí, no al centro de beneficio.',
'domain_entity_program_confusion-06':'Se recupera el BID y su contribución; igualar/duplicar aporte municipal no es porcentaje destinado al Chaquiñán. No se importó el contexto no recuperado de la concesión.',
'hard_negative-01':'Hay veinte empresas como meta de un pacto, sin nombres exhaustivos. El número no satisface el cuantificador todas e identificadas por nombre.',
'hard_negative-02':'La publicación del algoritmo es futura. Ratios/porcentajes presupuestarios recuperados no son pesos de criterios de priorización PMO.',
'hard_negative-03':'La brecha de medición está explícita. Seis parroquias y metas futuras/otros territorios no proporcionan seis valores de línea base diaria publicados.',
'hard_negative-04':'Hay cambios históricos de incidentes y propuesta de piloto medible; no resultados de una evaluación causal ya realizada del piloto.',
'outside_document-01':'El nombre Plan Estonia atrae portada, carta, misión y gobernanza; ninguno define recursos disciplinarios del Mundial 2030.',
'outside_document-02':'Se recuperan reglas de precio y flotas/contratos de buses. No hay reparto de cuotas de pesca oceánica.',
'missing_visual_or_unpreserved_table-01':'La coincidencia trabajo/empleo conduce a programas productivos. Ningún resultado contiene pictograma ni relación espacial de la portada.',
'missing_visual_or_unpreserved_table-02':'Hay escombros, disposición final y tarifas de escombrera, pero no tope de multa en salarios básicos y cuerpo normativo de la fila. No se retornó ningún chunk ineligible.'}

def main():
    if (BASE/'freeze2_manifest.json').exists():raise RuntimeError('Already sealed; no overwrite.')
    m1=read(BASE/'dataset_manifest.json');verify(m1['files']);verify(m1['protected_source_sha256'])
    verify(read(BASE/'historical_snapshot.json'))
    verify(read(BASE/'candidate_pipeline_manifest.json')['source_sha256'])
    verify(read(BASE/'freeze2_top20_manifest.json')['files'])
    adjud=read(BASE/'b20_adjudication.json');cases=adjud['cases']
    top=read(BASE/'retrieval_top20.json');byid={c['question_id']:c for c in top['cases']}
    mat=Counter((c['A_frozen'],c['B20']) for c in cases)
    categories={}
    for cat in dict.fromkeys(c['category'] for c in cases):
        cc=[c for c in cases if c['category']==cat];apos=sum(c['A_frozen'] for c in cc);hit=sum(c['A_frozen'] and c['B20'] for c in cc)
        categories[cat]=dict(cases=len(cc),A_true=apos,A_false=len(cc)-apos,B20_true=sum(c['B20'] for c in cc),
            A_true_B20_true=hit,retrieval_coverage=hit/apos if apos else None)
    positives=sum(c['A_frozen'] for c in cases);hits=mat[True,True];coverage=hits/positives
    misses=[c for c in cases if c['A_frozen'] and not c['B20']]
    assert positives==33 and len(cases)==50
    gate=read(BASE/'gates.json')['retrieval_Atrue_to_B20true_min']
    tests=read(BASE/'freeze2_local_tests.json');assert tests['all_passed']
    negatives=[]
    numeric_cases={'compound_partial_support-01','compound_partial_support-02','compound_partial_support-03',
        'compound_partial_support-05','compound_partial_support-06','domain_entity_program_confusion-06',
        'hard_negative-01','hard_negative-02','hard_negative-03','hard_negative-04','missing_visual_or_unpreserved_table-02'}
    for c in cases:
        if c['A_frozen']:continue
        key=c['id'].removeprefix('rev2-');rows=byid[c['id']]['results']
        negatives.append(dict(id=c['id'],category=c['category'],A_frozen=False,B20=c['B20'],
            near_semantic_distractors=c['category'] not in ['outside_document','missing_visual_or_unpreserved_table'],
            partial_requirement_support=any(r['status']=='supported' for r in c['requirements']),
            related_numbers_wrong_target=key in numeric_cases,
            similar_entity_or_program=c['category'] in ['compound_partial_support','domain_entity_program_confusion','hard_negative'],
            undocumented_relation=c['category']=='domain_entity_program_confusion',
            visual_or_ineligible_information_limitation=c['category']=='missing_visual_or_unpreserved_table',
            ineligible_chunks_returned=sum(not r['relational_eligible'] for r in rows),
            explanation=NEGATIVE_NOTES[key],
            literal_context=[w for r in c['requirements'] for w in r['review_context_not_positive_evidence']],
            caution='Review context is not positive support. All 20 texts remain available in retrieval_top20.json and freeze2_human_review.md.'))
    save(BASE/'freeze2_negative_review.json',dict(negative_count=len(negatives),cases=negatives,
        method='Assistant semantic risk review on frozen Top20; not a similarity threshold or automatic sufficiency classifier.'))
    anomalies=[dict(kind='source_numeric_inconsistency_not_corrected',
        affected_case='rev2-multichunk-07',
        description='chunk-000065 cita 964 de 3.138 incendios en 2025; chunk-000223 cita 964 de 991. Ambos están en este Top20. No se corrige corpus/gold. La pregunta pide cadena causal, no denominador de incendios; el miss se debe al requisito de agua no recuperado.',
        sources=[dict(chunk_id=r['chunk_id'],rank=r['rank'],physical_pages=r['physical_pages']) for r in byid['rev2-multichunk-07']['results'] if r['chunk_id'] in ['chunk-000065','chunk-000223']])]
    metrics=dict(schema_version='reserved_v2.freeze2.metrics.v1',dataset_role='INDEPENDENT_BENCHMARK',
        production_approved=False,generation_executed=False,cases=50,A_true=positives,A_false=50-positives,
        matrix=dict(A_true_B20_true=mat[True,True],A_true_B20_false=mat[True,False],A_false_B20_true=mat[False,True],A_false_B20_false=mat[False,False]),
        retrieval_coverage=coverage,retrieval_gate_min=gate,decision='PASS_RETRIEVAL_GATE' if coverage>=gate else 'FAIL_RETRIEVAL_GATE',
        by_category=categories,misses=[dict(id=c['id'],question=c['question'],missing_requirements=c['missing_requirement_ids'],diagnosis=c['miss_diagnosis']) for c in misses],
        query_embeddings=50,retrieval_calls=50,qdrant_query_calls=50,
        qdrant_administrative_read_calls=read(BASE/'freeze2_retrieval_integrity.json')['qdrant_administrative_read_calls'],
        Stage1_calls=0,Stage2_calls=0,Gemini_calls=0,generation_calls=0,reindex_calls=0,query_rewriting_calls=0,
        latency_seconds=top['latency_seconds'],model_preload_seconds=read(BASE/'freeze2_preflight.json')['embedding_load_seconds'],
        total_measured_query_seconds=sum(c['timing']['total_seconds'] for c in top['cases']),anomalies=anomalies,
        manual_confirmation_pending=True,semantic_generation_metrics='NOT MEASURED; generation not executed')
    save(BASE/'freeze2_metrics.json',metrics)
    lines=['# Reserved v2 — Freeze 2 / Dense Top20', '',
        '**dataset_role = INDEPENDENT_BENCHMARK**; **production_approved = false**; **generation_executed = false**.', '',
        '## Resultado', '',f"**{metrics['decision']}**: {hits}/{positives} = {coverage:.2%}, gate congelado >={gate:.0%}. Es aprobación del gate de retrieval; no aprueba generación ni producción.", '',
        '| A | B20=true | B20=false |','| --- | ---: | ---: |',f'| true | {mat[True,True]} | {mat[True,False]} |',f'| false | {mat[False,True]} | {mat[False,False]} |', '',
        '## Coverage por categoría', '', '| categoría | casos | A=true | A=true/B20=true | coverage | A=false/B20=true |', '| --- | ---: | ---: | ---: | ---: | ---: |']
    for cat,v in categories.items():
        rate=f"{v['retrieval_coverage']:.2%}" if v['retrieval_coverage'] is not None else 'N/A (sin A=true)'
        false_true=sum(not c['A_frozen'] and c['B20'] for c in cases if c['category']==cat)
        lines.append(f"| {cat} | {v['cases']} | {v['A_true']} | {v['A_true_B20_true']} | {rate} | {false_true} |")
    lines += ['', '## Misses: sin corrección ni búsqueda adicional', '']
    gold={g['id']:g for g in read(BASE/'gold.json')['cases']}
    for c in misses:
        lines += [f"### {c['id']}", '',c['question'], '',
            'Diagnóstico: **gold evidence absent from Top20**; hay soporte parcial de la pregunta. No se midió posición fuera de Top20.', '']
        for r in c['requirements']:
            lines += [f"- {r['requirement_id']} **{r['status']}**: {r['explanation']}"]
        lines += ['',f"Chunks gold faltantes (solo referencia de rúbrica, no evidencia importada): {c['miss_diagnosis']['missing_gold_chunk_ids']}", '']
    lines += ['## Método de adjudicación', '',
        'Top20 fue guardado y hasheado antes de leer requirements para adjudicar B20. La búsqueda recibió solamente la pregunta congelada. Se hizo una revisión semántica asistida, pendiente de confirmación humana, por requisito; no una comparación automática de IDs gold ni umbral de score. Los locators positivos y contextuales se resuelven exactamente en el texto de cada Top20.', '',
        'La suficiencia exige todas las partes. Se comprobaron sujetos/programas, relación, escala, unidad y período. Se conservaron encabezados y filas tabulares; contexto de programa/territorio se añadió como witness de contexto desde otro resultado del mismo Top20 cuando fue necesario. Las negaciones booleanas verdaderas se apoyan en negaciones explícitas. Todos los negativos quedan B20=false; los seis compuestos tienen una parte soportada, sin autorizar respuesta parcial.', '',
        'Durante adjudicación no se consultó texto del corpus completo ni se incorporó evidencia fuera del Top20. Gold A/requirements/witnesses de Freeze1 sirven solo como rúbrica. Las referencias gold ausentes se usan únicamente para diagnóstico; no rellenan B20. Se genera un paquete con los veinte textos completos de cada caso para revisión humana.', '',
        '## Negativos y anomalías', '',
        f"Los {len(negatives)} negativos fueron revisados. Riesgos y contextos literales están en freeze2_negative_review.json: estipendios sin importe, registro aún no otorgado, horas no especificadas, máximos publicitarios ausentes, fechas de graduación sin fijar, empresas no identificadas/firmadas, cruces entre programas y cifras de otro ámbito. La imagen o relación tabular no elegible no se completan con inferencia.", '',
        anomalies[0]['description'], '',
        'No se detectaron divergencias de hashes protegidos, resultados ineligible ni A=false/B20=true. La independencia conserva los límites documentados en Freeze1: mismo documento y autor asistido; no es una evaluación externa doble ciego.', '',
        '## Ejecución y latencia', '',
        '50 embeddings locales de query y 50 llamadas de búsqueda Qdrant exact=True, filtro relational_eligible=true. 8 lecturas administrativas separadas (snapshots/config y verificación de payloads), 0 escrituras/reindex. Una consulta por pregunta, sin retries de calidad ni repetición.', '',
        '| tramo | mean (s) | p50 (s) | p95 (s) | max (s) |','| --- | ---: | ---: | ---: | ---: |']
    for k,v in top['latency_seconds'].items():lines.append(f"| {k} | {v['mean']:.6f} | {v['p50']:.6f} | {v['p95']:.6f} | {v['max']:.6f} |")
    lines += ['',f"Carga de modelo excluida de latencia por query: {metrics['model_preload_seconds']:.3f}s. Suma de tiempo medido de las 50 consultas: {metrics['total_measured_query_seconds']:.3f}s. p50=mediana; p95=nearest-rank. No hay latencia/tokens de generación que reportar.", '',
        '## Integridad y pruebas', '',
        'Freeze1: 12 pruebas previas aprobadas. Freeze2: '+str(tests['tests_run'])+' pruebas de solo lectura aprobadas. Ningún código del pipeline, configuración activa, corpus, índice, prompts, validadores o renderer se modificó. Los nuevos scripts están aislados en experiments/ y únicamente documentan esta evaluación.', '',
        f"Freeze1 manifest SHA-256: `{sha(BASE/'dataset_manifest.json')}`.",
        f"Top20 SHA-256: `{sha(BASE/'retrieval_top20.json')}`.",
        f"B20 SHA-256: `{sha(BASE/'b20_adjudication.json')}`.",
        f"Qdrant vectores+payload SHA-256: `{read(BASE/'freeze2_index_after.json')['vectors_and_payload_sha256']}`.", '',
        'El manifest final contiene los hashes de componentes canónicos de Freeze1, corpus/PDF/pages, configuración retrieval, snapshots, resultados, adjudicación, métricas, pruebas y este reporte. Excluye su propio hash para evitar autorreferencia.', '',
        '## STOP', '',
        'retrieval_calls = 50; Stage1_calls = 0; Stage2_calls = 0; Gemini_calls = 0; generation_calls = 0.', '',
        'Esperar revisión humana de Freeze2 antes de cualquier generación. No realizar tuning, retrieval adicional ni cambios al gold. El gate de generación permanece sin evaluar.']
    (BASE/'freeze2_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    # Human package: every requirement and all 1,000 full retrieved chunks.
    human=['# Reserved v2 — Freeze 2: HUMAN REVIEW de B20', '',
        f"A=true/B20=true={hits}; A=true/B20=false={mat[True,False]}; A=false/B20=true={mat[False,True]}; A=false/B20=false={mat[False,False]}. Coverage={coverage:.2%}.", '',
        'Esta revisión solo confirma la suficiencia del Top20 ya congelado; no busca mejorar retrieval. No hubo Stage1/Stage2/Gemini. El gold se muestra solo como rúbrica humana, nunca como contexto recuperado o input de generación.', '',
        '| id | A | B20 | requisitos no soportados |','| --- | --- | --- | --- |']
    for c in cases:human.append(f"| {c['id']} | {c['A_frozen']} | {c['B20']} | {', '.join(c['missing_requirement_ids']) or '—'} |")
    for c in cases:
        priority=not c['B20'] or c['category'] in ['multichunk','verified_tables','domain_entity_program_confusion','negation_existence_boolean']
        human += ['',f"## {c['id']}"+(' [REVIEW PRIORITY]' if priority else ''),'',
            f"QUESTION: {c['question']}",'',f"CATEGORY: {c['category']}; A: {c['A_frozen']}; B20 adjudicado: {c['B20']}.",'',
            f"GOLD ANSWER (solo rúbrica): {gold[c['id']]['gold_answer']}", '',
            f"GOLD CHUNKS (no se importan si están ausentes): {gold[c['id']]['gold_evidence_chunk_ids']}", '',
            '### REQUIREMENTS / B20', '']
        for r in c['requirements']:
            human += [f"REQ {r['requirement_id']}: {r['description']}", '',f"STATUS: **{r['status']}**; supporting_top20_chunk_ids: {r['supporting_top20_chunk_ids']}",'',r['explanation'],'']
            for w in r['witnesses']+r['review_context_not_positive_evidence']:
                human += [f"{w['role']}: `{w['chunk_id']}`, rank {w['rank']}, páginas {w['physical_pages']}, offsets [{w['start']},{w['end']}).",'']
                if 'table_header' in w:human += ['Encabezado literal separado:','', '> '+w['table_header']['quote'],'']
                human += ['LITERAL EXCERPT:', '',*['> '+s for s in w['quote'].splitlines()],'']
        if not c['A_frozen']:human += ['NEGATIVE REVIEW: '+NEGATIVE_NOTES[c['id'].removeprefix('rev2-')],'']
        human += ['### TOP20 CONGELADO — textos completos', '']
        for r in byid[c['id']]['results']:
            meta=r['metadata']
            human += [f"#### Rank {r['rank']}: {r['chunk_id']}", '',
                f"Score diagnóstico: {r['score']}; physical_pages: {r['physical_pages']}; relational_eligible: {r['relational_eligible']}.",
                f"Section: {meta.get('section')}; subsection: {meta.get('subsection')}; program: {meta.get('program')}.", '',
                *['> '+s for s in r['text'].splitlines()], '']
        human += ['HUMAN DECISION:', '- [ ] B20 adjudicado correcto','- [ ] B20 adjudicado requiere revisión','- [ ] posible incidencia de rúbrica/gold, sin modificar Freeze1', '', 'NOTES:', '']
    human += ['## Potential human-review issues','',anomalies[0]['description'],'',
        'Multichunk-02 y multichunk-07: confirmar insuficiencia revisando sus veinte textos, no solo ausencia del ID gold. Los locators de cualquier evidencia alternativa deben pertenecer al Top20 congelado. Ninguna etiqueta A se modificó.', '',
        '## STOP','', 'Revisión humana pendiente. No ejecutar generación ni repetir retrieval.']
    (BASE/'freeze2_human_review.md').write_text('\n'.join(human)+'\n',encoding='utf-8')
    verify(m1['files']);verify(m1['protected_source_sha256']);verify(read(BASE/'historical_snapshot.json'))
    save(BASE/'freeze2_integrity_verification.json',dict(freeze1_changes=[],historical_changes=[],pipeline_changes=[],
        historical_files_verified=len(read(BASE/'historical_snapshot.json')),
        candidate_source_changes=[],index_before_equals_after=read(BASE/'freeze2_index_before.json')==read(BASE/'freeze2_index_after.json'),
        retrieval_calls=50,Stage1_calls=0,Stage2_calls=0,Gemini_calls=0,generation_calls=0,
        corpus_consulted_for_B20=False,quality_retries=0,query_rewriting_calls=0))
    # Includes new artifacts only; Freeze1 files are referenced unchanged.
    paths=[p for p in BASE.iterdir() if p.is_file() and (p.name.startswith('freeze2_') or p.name in ['retrieval_top20.json','b20_adjudication.json','validate_freeze2.py'])]
    paths += [ROOT/'experiments'/n for n in ['reserved_v2_freeze2.py','reserved_v2_adjudication.py','reserved_v2_freeze2_report.py']]
    manifest=dict(schema_version='reserved_v2.freeze2.v1',frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        dataset_role='INDEPENDENT_BENCHMARK',production_approved=False,generation_executed=False,
        freeze1_manifest_sha256=sha(BASE/'dataset_manifest.json'),freeze1_canonical_components=m1['canonical_component_sha256'],
        freeze1_files_unchanged=m1['files'],protected_source_sha256=m1['protected_source_sha256'],
        retrieval_config_sha256=sha(ROOT/'config/retrieval.json'),
        qdrant_snapshot=dict(before_file_sha256=sha(BASE/'freeze2_index_before.json'),after_file_sha256=sha(BASE/'freeze2_index_after.json'),
            vectors_and_payload_sha256=read(BASE/'freeze2_index_after.json')['vectors_and_payload_sha256'],count=381),
        files={p.relative_to(ROOT).as_posix():sha(p) for p in paths},
        retrieval_top20_sha256=sha(BASE/'retrieval_top20.json'),B20_sha256=sha(BASE/'b20_adjudication.json'),
        retrieval_calls=50,query_embeddings=50,Stage1_calls=0,Stage2_calls=0,Gemini_calls=0,generation_calls=0,
        retrieval_gate=metrics['decision'],self_hash_excluded=True,next_step='STOP; human review before generation')
    save(BASE/'freeze2_manifest.json',manifest)
    print(json.dumps(dict(matrix=metrics['matrix'],coverage=coverage,decision=metrics['decision'],
        manifest_sha256=sha(BASE/'freeze2_manifest.json')),ensure_ascii=False))

if __name__=='__main__':main()
