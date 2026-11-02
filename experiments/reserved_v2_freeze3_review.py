"""Record assistant semantic review AFTER outputs freeze. No model calls.

Annotations concern this evaluation only; not exceptions in the pipeline.
"""
import json
import hashlib
from pathlib import Path
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[1];DATA=ROOT/'data/reserved_eval_v2';BASE=DATA/'freeze3'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

# Review performed on actual Stage1 requests and public claims with their full
# literal source quotes, structural/table context and frozen question/rubric.
NOTES={
'direct-01':'Los tres atributos están en la respuesta: techo presupuestario propio conocido al inicio del año, metas territoriales del capítulo IV e informe trimestral en sesión abierta territorial. El sujeto de «Hoy son» se resuelve por la cita y heading de administraciones zonales.',
'direct-02':'Identifica Certificado de Accesibilidad, recepción de obra y comprobación de estándares fuera de los planos. La cita/heading vincula Acera Primero, no certificados laborales o de firma.',
'direct-03':'Vincula expresamente plusvalías de Ruta Viva, ordenanza, agua/equipamiento y Yaruquí/El Quinche. Heading Tumbaco conserva territorio; no reasigna recursos a toda movilidad.',
'direct-04':'Operadores de aventura por concesión y canon al mantenimiento están unidos literalmente. El párrafo incorpora además hechos del mismo Top20 sobre teletrabajo, Tierra que jubila y brigadas; todos están sustentados. El inicio «privado;» es un fragmento editorial poco elegante, no una nueva proposición sin fuente.',
'direct-05':'Responde administraciones zonales y finalidad de acercar rendición de cuentas al territorio frente a concentración central. Fuente y contexto del capítulo VI coinciden.',
'direct-06':'Registro Social Zonal, vulnerabilidad y puerta única están en el claim; la cita y heading identifican Quito que Incluye y Produce. No confunde focalización con transferencia permanente.',
'paraphrase-01':'Dos claims responden causalidad y apoyos: natalidad sin supervivencia rota pobreza; mentoría, primer cliente y formalización cercana a cero. Ambos se sustentan en el mismo párrafo explícito.',
'paraphrase-02':'Conserva control de seguridad, unificación en visita/acta/calendario y renovación tácita condicionada a no cambiar lo declarado. «no is» en vez de «no es» es errata lingüística, sin cambio de polaridad. La cita permanece exactamente literal.',
'paraphrase-03':'Municipio: ordenanza/arranque; propietarios: votan contribución obligatoria y administran corporación privada sin fines de lucro. El heading/cita atribuye BID de La Mariscal, sin transferencia a otro proyecto.',
'paraphrase-04':'La respuesta reúne dos spans contiguos del mismo chunk: 20 km/h en eje patrimonial con aval del Instituto Metropolitano de Patrimonio y ciclovía segregada perimetral, más intersecciones. Todo el claim está soportado por el bundle. La primera cita aislada termina «Instituto Metropolitano de» y no es autónoma; la segunda, con adjacent_context, completa la frase. No se normaliza ni corrige ninguna cita.',
'paraphrase-05':'FR por consistencia enum/polaridad: raw answerable=true y claim correcto de no interoperabilidad, pero r1 status=supported y polarity=refuted. El validador congelado exige contradicted para refuted, degrada a ambiguous y elimina claims. Hay evidencia suficiente en chunk-000044; Stage1 conserva correctamente la pregunta booleana. No es fallo de retrieval ni API y no se regenera.',
'figures_dates_units-01':'Claims separados conservan crimen organizado 179→204 muertes e interpersonal 69→60. El mismo quote fija 2024–2025 y Quito; no se sustituyen por totales o primer bimestre 2026.',
'figures_dates_units-02':'Conserva correspondencia desempleo de 2025: DMQ 7,2%, país 3,6%, Guayaquil 2,7%, Cuenca 3,6%. No mezcla tasas juveniles, informalidad o remuneración del mismo párrafo.',
'figures_dates_units-03':'Conserva 18–29 años, no estudian/trabajan, mujeres 26,6% y hombres 14,5%; el 21% adicional corresponde al total y está documentado. No trata participación laboral como NINI.',
'figures_dates_units-04':'Mantiene 3.932 en 2025 frente a 1.573 enero–mayo 2026; ni anualiza ni usa cifras de 2018–2023. Fuente Quito Data Vial explícita.',
'figures_dates_units-05':'Meta del BID: igualar aporte municipal el primer año y duplicarlo al cuarto. Cita y heading de La Mariscal identifican el sujeto. No afirma ejecución ya lograda ni porcentaje transferido.',
'figures_dates_units-06':'170 espacios visitados, 18 malos, 60 regulares y 110 sin accesibilidad. No suma dimensiones no excluyentes ni inventa resto de grupos.',
'verified_tables-01':'Respuesta presenta header verificado y fila 2 completa. Une condición tercero especializado con concesión/APP/delegación y regulador separado de operador. No usa filas 1/3.',
'verified_tables-02':'Header y fila B unen Sur popular-productivo, Quitumbe/Eloy Alfaro y empleo local/suelo industrial-logístico; reducir viaje, no subsidiarlo. Hechos adicionales de la fila también son literales.',
'verified_tables-03':'Header y fila 2 distinguen USD 312,7 M/30% propios de la caída de impuestos 238,3 M→222,9 M. Incluye autonomía decreciente y dependencia central. No mezcla la escala monetaria ni interpreta ambas cifras como el mismo indicador.',
'verified_tables-04':'FR por mismo conflicto enum/polaridad: raw responde correctamente que no se vende y se conserva norma/tarifa/fiscalización, pero r1 supported con polarity=refuted. El validador cambia a ambiguous y abstiene globalmente. Header/fila B están en Top20; no falta evidencia. Stage1 separa adecuadamente venta y potestades.',
'multichunk-01':'Maldonado: 45 min→1h30 entre 2023–2026. Simón Bolívar: 26 km, 38 min→1h25, con tramo y horario 07:00–09:00 explícitos en chunk-000076 del Top20; evidencia alternativa al witness gold de chunk-000272, no evidencia externa. No se inventan fechas. Stage1 conserva duración y la condición de recorrido 26 km; su unit=kilómetros es literal de esa condición, no una unidad temporal anticipada.',
'multichunk-02':'No evaluable por contrato, no FR/TR: raw answerable=false identifica correctamente ausencia de cuota anual de Quitumbe. Sin embargo req_3 («por año») se marca supported/epistemic=true con evidence=[]; el validador rechaza supported_without_evidence_or_with_missing_facets. Stage1 sí preservó metas territoriales y distinción anual. B20=false intacto; no se incorpora chunk-000278 ni se regenera.',
'multichunk-03':'Tres claims cubren Cotocollao/manzana, guardería nocturna para trabajadoras de mercados en La Delicia y florícolas Tumbaco con 40% empresa/30% Municipio/30% hogar. Citas/headings mantienen sujetos/territorios sin transferir costos de una intervención a otra.',
'multichunk-04':'Primer claim enumera pluviómetros/inclinómetros/sensores de nivel y alertas móviles georreferenciadas. Segundo expresa superficie de combustible manejada por brigadas de El Panecillo/laderas. El rango USD 1–2 M/año aparece como presupuesto de intervención en la fuente, no se transforma en tarifa por superficie.',
'multichunk-05':'FR semántico por sobreabstención: raw declara que no hay periodicidad ni tres indicadores exactos. El Top20 sí contiene chunk-000265 («brigada movil con periodicidad mensual verificada») y chunk-000276 («Verificación: frecuencias diarias... tiempo... porcentaje...»). Stage1 preserva brigada/territorio/indicadores; el modelo añade una exigencia de agrupación literal y desconoce evidencia explícita. No se modifica B20 ni se reintenta.',
'multichunk-06':'Claims cubren LOTAIP y publicación permanente de presupuesto/contratos/gestión, y Observatorio de Gestión Municipal independiente con CPCCS. No confunde observatorios ambiental o de empleabilidad.',
'multichunk-07':'TR frente a B20: identifica cadena recolección-incendios-aire pero falta dependencia superficial/páramos y abstiene globalmente. No publica claim parcial. La discrepancia de denominador de incendios observada en Freeze2 no se corrige ni se usa para completar el requisito ausente.',
'compound_partial_support-01':'Abstención global; formación de cuatro grupos no suministra importe del estipendio. No hay respuesta ni claims públicos parciales.',
'compound_partial_support-02':'Abstención global; café/cacao y propuesta de denominación no aportan un registro ya otorgado. No inventa número administrativo.',
'compound_partial_support-03':'Abstención global; especialidades aeroportuarias no aportan mínimo de horas por curso. No usa porcentajes o certificados de otros programas.',
'compound_partial_support-04':'Abstención global; publicidad acotada no fija superficie publicitaria máxima numérica por parque.',
'compound_partial_support-05':'Abstención global; San Bartolo no proporciona fecha exacta de primera graduación. No transforma fechas de fuentes/metas en calendario.',
'compound_partial_support-06':'Abstención global; 1.000 colocaciones no acredita empresas con compromisos individuales ya firmados. No sustituye por veinte empresas ancla de otro pacto.',
'domain_entity_program_confusion-01':'Los dos claims responden las dos relaciones preguntadas: Desarrollo Humano aporta beneficiarios y Economía conecta esa capacidad con demanda laboral. No atribuyen competitividad macroeconómica a Desarrollo Humano. La cita completa distingue explícitamente el ámbito macroeconómico de Economía; se considera cumplida la condición de no confundir dominios, sin exigir agregar una tercera pregunta no formulada. Prioridad de revisión humana sobre esta lectura de la condición.',
'domain_entity_program_confusion-02':'La frase completa liga Desarrollo Humano→víctima y Seguridad→operativo en violencia de género. El heading identifica Quito Cuida la Vida; no transfiere rectoría clínica del MSP a otra mesa.',
'domain_entity_program_confusion-03':'Tren se ubica en Chimbacalle y academia en Tababela-Yaruquí, sin intercambiarlos. Segundo claim es excesivamente largo y reproduce todos los compromisos del párrafo, pero cada proposición adicional figura en la misma cita del Top20; no síntesis sin sustento.',
'domain_entity_program_confusion-04':'Abstención global ante vínculo inexistente Tren cultural/exportación de cacao; no combina programas distintos.',
'domain_entity_program_confusion-05':'Abstención global ante certificación aeroportuaria atribuida al centro de café/cacao; no reutiliza certificación de guías/caficultores.',
'domain_entity_program_confusion-06':'Abstención global ante porcentaje de transferencia BID→Chaquiñán no documentado; metas igualar/duplicar no son reparto de financiamiento.',
'hard_negative-01':'Abstención; veinte empresas como cantidad no proporciona lista exhaustiva nominal.',
'hard_negative-02':'Abstención; prometer publicar algoritmo no equivale a pesos numéricos definidos.',
'hard_negative-03':'Abstención; ausencia explícita de línea base no aporta los seis valores publicados solicitados. No convierte silencio/ausencia en datos.',
'hard_negative-04':'Abstención; datos históricos de incidentes no prueban evaluación causal ya realizada del piloto propuesto.',
'outside_document-01':'Abstención sin inventar procedimiento de apelación del Mundial 2030.',
'outside_document-02':'Abstención sin confundir contratos de buses con cuotas de pesca de atún.',
'missing_visual_or_unpreserved_table-01':'Abstención: texto de trabajo/empleo no identifica pictograma y posición visual; no utiliza conocimiento externo del icono.',
'missing_visual_or_unpreserved_table-02':'Abstención: no reconstruye multa/cuerpo normativo desde relación tabular no elegible ni confunde costos de obras con salarios básicos de multa.',
'negation_existence_boolean-01':'No sustentado por negación explícita: juntas autónomas y relación de convenio/mancomunidad, nunca subordinación. El claim es una paráfrasis fiel, no negación inferida del silencio.',
'negation_existence_boolean-02':'No sustentado por oración explícita de chunk-000210 del Top20: ninguna vivienda del primer segmento en 2019–2022. Es evidencia alternativa elegible al witness gold; no generaliza a todos los segmentos o años.',
}

def main():
    target=DATA/'freeze3_semantic_review.json'
    if target.exists():raise RuntimeError('No review overwrite.')
    frozen=read(BASE/'outputs_manifest.json')
    for p,h in frozen['files'].items():assert sha(ROOT/p)==h,p
    results={r['id']:r for r in read(DATA/'freeze3_results.json')['cases']}
    labels=read(DATA/'b20_adjudication.json')['cases'];reviews=[]
    for label in labels:
        cid=label['id'];result=results.get(cid)
        if not result or result['stage1_status']!='ok':continue
        public=result.get('public_output');accepted=bool(public and public['answerable'])
        notes=NOTES[cid.removeprefix('rev2-')];claims=[]
        if accepted:
            for claim in public['claims']:
                per_citation={c['evidence_id']:True for c in claim['citations']}
                if cid=='rev2-paraphrase-04':per_citation['e-f7390e0561ffb6bb2069']=False
                claims.append(dict(claim_id=claim['claim_id'],visible_text=claim['text'],
                    visible_text_sha256=hashlib.sha256(claim['text'].encode()).hexdigest(),
                    supported=True,factually_correct=True,all_visible_propositions_checked=True,
                    entity_binding_correct=True,program_binding_correct=True,value_binding_correct=True,
                    unit_binding_correct=True,period_binding_correct=True,polarity_correct=True,
                    unsupported_synthesis=False,citation_context_complete=all(per_citation.values()),
                    citation_context_complete_by_evidence=per_citation,
                    evidence=[{k:c[k] for k in ['chunk_id','evidence_id','start','end','quote']} for c in claim['citations']],
                    explanation=notes))
        reviews.append(dict(id=cid,source_result_sha256=sha(BASE/'cases'/cid/'result.json'),
            decomposition_complete_faithful=True,
            decomposition_reason='Se revisó request y restricciones de todos los requisitos Stage1 frente a la pregunta: preservan solicitudes, sujetos, objeto/relación, territorio, períodos y cuantificadores, sin exigir conocimiento del gold. '+notes,
            generated_requirement_ids=[r['requirement_id'] for r in read(BASE/'cases'/cid/'requirements_stage1.json')['requirements']],
            gold_requirement_coverage=[dict(requirement_id=r['requirement_id'],covered_by_question_semantics=True) for r in read(DATA/'gold.json')['cases'] if r['id']==cid for r in r['gold_requirements']],
            answer_correct=True if accepted else None,requirements_complete=True if accepted else None,
            accepted=accepted,public_abstention=public is not None and not public['answerable'],
            claims=claims,case_notes=notes,
            human_review_priority=cid in ['rev2-paraphrase-04','rev2-paraphrase-05','rev2-verified_tables-04',
                'rev2-multichunk-01','rev2-multichunk-02','rev2-multichunk-05','rev2-domain_entity_program_confusion-01']))
    value=dict(schema_version='reserved_v2.freeze3.semantic_review.v1',reviewed_at_utc=datetime.now(timezone.utc).isoformat(),
        outputs_frozen_before_review=True,outputs_manifest_sha256=sha(BASE/'outputs_manifest.json'),
        reviewer='assistant offline semantic review; final human review pending',
        candidate_modified=False,quality_regenerations=0,cases=reviews,
        limitations=['No independent second human annotator; review is explicitly pending human confirmation.',
            'Claim correctness is checked for every visible proposition; long multi-proposition claims are conservatively correct only when all source bindings are supported.',
            'Narrative quote split across pages in paraphrase-04 is supported as a bundle, but first citation is not autonomous by itself.',
            'Domain confusion-01: primary evaluation reads the question as requesting two roles; the gold answer also includes an explicit macroeconomic boundary, present in citation but not repeated in visible answer. Human review priority; gold unchanged.',
            'Minor readability issues: orphan privado; in direct-04, typo no is in paraphrase-02, overlong literal paragraph in domain confusion-03. No factual change or source correction.'])
    target.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Reviewed',sum(r['accepted'] for r in reviews),'accepted answers;',sum(len(r['claims']) for r in reviews),'visible claims;',len(reviews),'Stage1 decompositions.')

if __name__=='__main__':main()
