"""Seal offline assistant adjudication of the ALREADY frozen Reserved v2 Top20.

Not a classifier or pipeline change. Case annotations are evaluation records only.
Only frozen Top20 and Freeze1 rubric are read as semantic evidence.
"""
import hashlib
import json
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'data/reserved_eval_v2'
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v): p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def verify(files):
    bad=[p for p,h in files.items() if sha(ROOT/p)!=h]
    if bad: raise RuntimeError('Protected artifacts changed: '+repr(bad))

# Explicit review annotations, written after reading retrieved literal passages.
# Each tuple is (status, semantic explanation), in frozen requirement order.
NOTES={
'direct-01':[('supported','El pasaje enumera exactamente tres atributos: techo presupuestario propio conocido al inicio del año, metas territoriales del capítulo IV e informe trimestral público en sesión abierta territorial. No sustituirlos por las cinco capas o contratos de titulares.')],
'direct-02':[('supported','El certificado es de Accesibilidad y condiciona la recepción de obra para verificar cumplimiento real, no solo planos. El título de Acera Primero también está en Top20; no confundir con certificado electrónico o laboral.')],
'direct-03':[('supported','La misma cláusula vincula captura de plusvalías de Ruta Viva, ordenanza, agua y equipamiento de Yaruquí y El Quinche. El perfil Tumbaco también está recuperado; no son gastos genéricos de toda movilidad.')],
'direct-04':[('supported','Ilaló Activo, senderos concesionados a operadores de aventura y canon para mantenimiento aparecen unidos literalmente. No asignar el canon a otro parque o al gasto corriente.')],
'direct-05':[('supported','El lugar es administraciones zonales y el propósito es acercar rendición de cuentas al territorio, no concentrarla en nivel central. No se exige inventar una dirección de cada sesión.')],
'direct-06':[('supported','Registro Social Zonal, métrica de vulnerabilidad y puerta única se vinculan explícitamente a focalización sin clientelismo. El programa Quito que Incluye y Produce también figura en el Top20.')],
'paraphrase-01':[('supported','La causalidad solicitada está explícita: aperturas sin supervivencia reproducen pobreza; las tres ayudas son mentoría, primer cliente y formalización cercana a cero. No confundir supervivencia empresarial con tasa de nuevas licencias.')],
'paraphrase-02':[('supported','Se rechaza eliminar el control y se propone una visita, acta y calendario; renovación tácita solo cuando no cambian condiciones declaradas. Se conserva esa condición y no se responde desregulación total.')],
'paraphrase-03':[('supported','La Mariscal y su BID están identificados: ordenanza y arranque municipal; propietarios votan contribución obligatoria y la administran mediante corporación privada sin fines de lucro. La contribución no es una renta voluntaria ni impuesto nacional.')],
'paraphrase-04':[('supported','Los dos spans contiguos de la misma apuesta distinguen coexistencia patrimonial a 20 km/h con aval del Instituto Metropolitano de Patrimonio y ciclovía segregada perimetral. El salto de página no rompe la relación; ambos textos completos están presentes.')],
'paraphrase-05':[('supported','La negación es expresa: reunir dieciséis dependencias en una pantalla no crea intercambio; los sistemas no se hablan y se siguen adjuntando documentos ya disponibles. No es una inferencia a partir del silencio.')],
'figures_dates_units-01':[('supported','Mismo período 2024–2025, dos categorías distintas: crimen organizado 179→204 muertes; interpersonal 69→60. Las cifras de totales y primer bimestre de 2026 son distintas y no sustituyen estos cambios.')],
'figures_dates_units-02':[('supported','La comparación del párrafo conserva DMQ 7,2%, nacional 3,6%, Guayaquil 2,7% y Cuenca 3,6%, encabezada por 2025. No intercambiar con desempleo juvenil, informalidad o ingreso laboral del mismo párrafo.')],
'figures_dates_units-03':[('supported','Para quienes tienen 18–29 años y no estudian ni trabajan: mujeres 26,6%, hombres 14,5%. El 21% agregado y participación laboral por sexo son cifras diferentes.')],
'figures_dates_units-04':[('supported','La fuente nombra Quito Data Vial: 3.932 en todo 2025 frente a 1.573 enero–mayo de 2026. No anualizar el segundo ni sustituirlo por 23.923 de 2018–2023.')],
'figures_dates_units-05':[('supported','El indicador se refiere a contribución privada del BID de La Mariscal: igualar el aporte municipal el primer año y duplicarlo al cuarto. No es porcentaje de gasto asignado a otro proyecto ni resultados ya logrados.')],
'figures_dates_units-06':[('supported','La oración identifica 170 espacios visitados y los conteos 18 malos, 60 regulares y 110 sin accesibilidad. Estado y accesibilidad no son clases excluyentes: hay evidencia para cada conteo sin sumarlos.')],
'verified_tables-01':[('supported','Encabezado y fila 2 preservados: condición tercero especializado con capital/incentivo de largo plazo → concesión, APP o delegación, con regulador separado del operador. No se combinan celdas de filas 1/3.')],
'verified_tables-02':[('supported','La fila B une Sur popular-productivo con Quitumbe/Eloy Alfaro y la regla empleo local, suelo industrial-logístico, reducir viaje y no subsidiarlo. Encabezados distinguen regla de hecho diagnóstico.')],
'verified_tables-03':[('supported','La fila 2 une recaudación de impuestos USD 238,3 M→222,9 M con autonomía decreciente y dependencia del Gobierno Central. Los USD 312,7 M/30% son otro dato de la misma celda, no la evolución pedida.')],
'verified_tables-04':[('supported','La fila B responde expresamente: activo no vendido, concesión con reversión; Municipio conserva norma, tarifa y fiscalización. No se toma el régimen de monopolio natural A o liquidación C.')],
'multichunk-01':[('supported','Maldonado Guajaló–Santo Domingo: 45 min→1h30, entre 2023 y 2026, según ese perfil.'),('supported','El texto de Calderón vincula Simón Bolívar con recorrido de 26 km y 38 min→1h25. No fija allí años; no se transfieren los de Maldonado.')],
'multichunk-02':[('insufficient','Los veinte resultados incluyen vouchers genéricos y certificación de 20.000 trabajadores para todo el programa, pero no la meta territorial de 5.000 jóvenes/año de Quitumbe. El nombre Quitumbe/campus no aporta la cuota anual. Se revisaron los veinte textos; no hay equivalente.'),('supported','El perfil Eloy Alfaro sí vincula reconocimiento de aprendizajes previos con 10.000 trabajadores con experiencia y sin título. Ese compromiso no se enuncia como anual; no sustituir por 20.000 distritales.')],
'multichunk-03':[('supported','El perfil La Delicia especifica manzana de cuidado en Cotocollao y guardería nocturna para trabajadoras de mercados.'),('supported','La cláusula del perfil Tumbaco vincula centros de cuidado con florícolas a 40% empresa, 30% Municipio y 30% hogar; el perfil territorial está también recuperado. No trasponer beneficiarios de La Delicia.')],
'multichunk-04':[('supported','La red multiamenaza utiliza pluviómetros, inclinómetros y sensores de nivel en quebradas, conectados a telefonía móvil georreferenciada.'),('supported','La medida de pago está explícitamente vinculada a brigadas de El Panecillo y laderas: superficie de combustible manejada. USD 1–2 M/año es un rango de intervención, no la unidad de remuneración solicitada.')],
'multichunk-05':[('supported','El perfil de seguridad del Chocó fija brigada móvil mensual verificada; no confundir con ruta quincenal de servicios sociales de otro enfoque.'),('supported','El perfil de movilidad enumera frecuencias diarias por parroquia, tiempo a centralidad cercana y porcentaje con servicio diario. Se piden indicadores, no una línea base numérica que el texto declara inexistente.')],
'multichunk-06':[('supported','LOTAIP y publicación permanente de información presupuestaria, contractual y de gestión están unidos en el texto.'),('supported','Se recupera Observatorio de Gestión Municipal independiente con participación de CPCCS para verificar el plan. No confundirlo con Observatorio Ambiental o de Empleabilidad.')],
'multichunk-07':[('supported','El diagnóstico recuperado une logística de recolección, quemas/incendios forestales y calidad del aire. No hace falta escoger un denominador de incendios de otro programa para sostener esta cadena.'),('insufficient','No hay en los veinte textos la proporción 90% del suministro superficial ni tres cuartas partes de captaciones de páramos. Alcantarillado 95,2%, tratamiento 2,85% o calidad del río 29/90 puntos miden otras relaciones. Conservación hídrica genérica tampoco aporta los dos denominadores.')],
'compound_partial_support-01':[('supported','El programa identifica entrenadores de ligas, promotoras, líderes parroquiales y tenientes políticos para primeros auxilios psicológicos.'),('insufficient','Se mencionan estipendios ligados a resultados, sin importe individual. Los montos de otras inversiones del Top20 no son salarios ni estipendios de esos participantes.')],
'compound_partial_support-02':[('supported','El centro de beneficio nombra café y cacao en el compromiso de marca/denominación Chocó Andino.'),('insufficient','No aparece número de registro ya otorgado. Una propuesta de marca o denominación no documenta concesión ni expediente registrado.')],
'compound_partial_support-03':[('supported','La academia de Tababela-Yaruquí enumera logística, seguridad, catering y mantenimiento.'),('insufficient','Ningún texto recuperado fija horas mínimas por cada curso; capacitación y certificación genéricas no son duraciones de esa academia.')],
'compound_partial_support-04':[('supported','Adopción empresarial con nomenclatura y publicidad acotada financia mantenimiento de parques lineales.'),('insufficient','Acotada es una limitación cualitativa; no proporciona máximo numérico de superficie publicitaria por parque.')],
'compound_partial_support-05':[('supported','El perfil Eloy Alfaro ubica el distrito de oficios en San Bartolo.'),('insufficient','No se recupera fecha exacta de graduación de primera promoción. Fechas de diagnósticos, censos o metas de otros programas no satisfacen esa relación temporal.')],
'compound_partial_support-06':[('supported','La Agencia de Empleo Inclusivo tiene meta de 1.000 colocaciones.'),('insufficient','No hay empresas individualizadas con compromisos firmados para esas colocaciones; empresas ancla de formación dual y meta de empleo no prueban firmas ni identidad de empleadores comprometidos.')],
'domain_entity_program_confusion-01':[('supported','En empleabilidad e inclusión: Desarrollo Humano aporta beneficiarios y Economía conecta con demanda laboral; la macrocompetitividad se atribuye a Economía. No se transfiere la rectoría educativa ni tareas de otra mesa.')],
'domain_entity_program_confusion-02':[('supported','La oración de violencia de género distingue Desarrollo Humano atiende víctima y Seguridad ejecuta operativo. La mención al MSP no sustituye ninguno de estos sujetos.')],
'domain_entity_program_confusion-03':[('supported','El compromiso cultural une Distrito del Tren con Chimbacalle.'),('supported','La academia aeroportuaria se localiza explícitamente en Tababela-Yaruquí; no se usa la academia genérica sin lugar.')],
'domain_entity_program_confusion-04':[('insufficient','Se recuperan Distrito del Tren cultural en Chimbacalle y café/cacao del Chocó, pero no un plan de exportación de cacao ejecutado por el Distrito del Tren. Unir ambos textos inventaría la relación.')],
'domain_entity_program_confusion-05':[('insufficient','Centro de beneficio y formación de guías/caficultores del Chocó no expiden certificación aeroportuaria. La academia de Tababela-Yaruquí aparece por separado sin delegación al centro agroproductivo.')],
'domain_entity_program_confusion-06':[('insufficient','Contribución de propietarios al BID y metas de igualar/duplicar aporte municipal no documentan transferencia obligatoria al Chaquiñán ni porcentaje. El contexto anterior del Chaquiñán no se recuperó y no se usa para B20.')],
'hard_negative-01':[('insufficient','Pacto con veinte empresas ancla es una cantidad propuesta; no hay lista exhaustiva nominal de veinte empresas en estos veinte resultados.')],
'hard_negative-02':[('insufficient','El algoritmo será publicado y priorizará incidencia, pero no se especifican pesos numéricos de cada criterio. Porcentajes de cartera o presupuesto no son coeficientes del algoritmo PMO.')],
'hard_negative-03':[('insufficient','El perfil de movilidad declara que hoy no existe línea base por parroquia; se pide medirla en año cero. Por tanto no están los seis valores solicitados. Cobertura futura/otros territorios no equivale a línea base publicada.')],
'hard_negative-04':[('insufficient','Se propone piloto con medición antes/después. Datos de incidentes previos de La Mariscal no son una evaluación causal ya realizada del piloto peatonal; no hay atribución de efectos al piloto.')],
'outside_document-01':[('insufficient','Los veinte textos sobre plan, administración y fuentes no contienen procedimiento disciplinario ni apelación del Mundial 2030. El nombre del plan no establece reglas deportivas internacionales.')],
'outside_document-02':[('insufficient','Se recuperan presupuesto, precios, transporte y flotas de buses, no cuotas pesqueras oceánicas de atún. Una regla genérica de precios no define el reparto solicitado.')],
'missing_visual_or_unpreserved_table-01':[('insufficient','Ninguno de los veinte textos describe el pictograma ni la posición encima de TRABAJO en la portada. Empleo/trabajo como tema no aporta evidencia visual ni espacial.')],
'missing_visual_or_unpreserved_table-02':[('insufficient','Los textos de residuos/escombros no contienen tope en salarios básicos asociado al cuerpo normativo de la fila solicitada. No está el chunk excluido ni un equivalente elegible; costos de obras no son multas.')],
'negation_existence_boolean-01':[('supported','La negación está expresamente documentada: juntas rurales son otro gobierno autónomo y la relación es convenio/mancomunidad, nunca subordinación administrativa. Permite responder No sin inferirlo del silencio.')],
'negation_existence_boolean-02':[('supported','Se afirma explícitamente que no se produjo una sola vivienda del primer segmento entre 2019 y 2022. No confundir con inexistencia de vivienda total o una promesa futura; la respuesta No está sustentada.')],
}

def literal(row,text):
    assert text and text in row['text']
    start=row['text'].index(text)
    return dict(chunk_id=row['chunk_id'],rank=row['rank'],start=start,end=start+len(text),quote=text,
        physical_pages=row['physical_pages'],role='review_context_not_positive_evidence')

def paragraph(row,needle):
    parts=[p for p in row['text'].split('\n\n') if needle in p]
    assert len(parts)==1,(row['chunk_id'],needle)
    return literal(row,parts[0])

def build():
    if (BASE/'b20_adjudication.json').exists(): raise RuntimeError('No adjudication overwrite.')
    freeze1=read(BASE/'dataset_manifest.json');verify(freeze1['files'])
    topfreeze=read(BASE/'freeze2_top20_manifest.json');verify(topfreeze['files'])
    top=read(BASE/'retrieval_top20.json');ranked={c['question_id']:c for c in top['cases']}
    gold=read(BASE/'gold.json')['cases']
    out=[]
    for c in gold:
        short=c['id'].removeprefix('rev2-');notes=NOTES[short]
        rows=ranked[c['id']]['results'];byid={r['chunk_id']:r for r in rows}
        assert len(notes)==len(c['gold_requirements'])
        rs=[]
        for req,(status,reason) in zip(c['gold_requirements'],notes):
            witnesses=[];context=[]
            if status=='supported':
                for w in req['witnesses']:
                    row=byid.get(w['chunk_id'])
                    if row is None: continue
                    assert row['text'][w['start']:w['end']]==w['quote']
                    witnesses.append({**literal(row,row['text'][w['start']:w['end']]),'role':'positive_evidence'})
                    if 'table_header' in w:
                        h=w['table_header'];assert row['text'][h['start']:h['end']]==h['quote']
                        witnesses[-1]['table_header']={**h,'chunk_id':row['chunk_id'],'rank':row['rank']}
                assert witnesses, (c['id'],req['requirement_id'])
            else:
                # Only context that is actually in this frozen Top20 is retained.
                for w in c['reviewed_context_not_positive_evidence']:
                    row=byid.get(w['chunk_id'])
                    if row is not None:
                        assert row['text'][w['start']:w['end']]==w['quote']
                        context.append(literal(row,row['text'][w['start']:w['end']]))
            rs.append(dict(requirement_id=req['requirement_id'],description=req['request'],status=status,
                supporting_top20_chunk_ids=sorted({w['chunk_id'] for w in witnesses}),
                witnesses=witnesses,review_context_not_positive_evidence=context,
                explanation=reason,reviewed_ranks=list(range(1,21)),score_used_for_support=False))
        # Extra contextual witnesses, all from the already frozen results.
        additions={
            'direct-02':[(0,200,'Programa 5',True)],
            'direct-03':[(0,294,'Tumbaco —',True)],
            'direct-06':[(0,235,'Programa 6',True)],
            'domain_entity_program_confusion-01':[(0,205,'Programa 1',True)],
            'domain_entity_program_confusion-02':[(0,238,'Programa 7',True)],
            'multichunk-02':[(0,209,'para certificar a 20.000',False),(0,208,'Financiaremos al estudiante',False)],
            'multichunk-03':[(1,294,'Tumbaco —',True)],
            'multichunk-07':[(1,219,'95,2%',False)],
            'domain_entity_program_confusion-06':[(0,285,'igualar el aporte municipal',False)],
            'outside_document-01':[(0,1,'PLAN ESTONIA',False)],
            'outside_document-02':[(0,192,'kilometro efectivamente prestado',False)],
            'missing_visual_or_unpreserved_table-01':[(0,288,'La Delicia —',False)],
            'missing_visual_or_unpreserved_table-02':[(0,222,'Con los escombros',False),(0,223,'tarifa regulada',False)],
        }
        for ix,n,needle,positive in additions.get(short,[]):
            row=byid.get(f'chunk-{n:06d}')
            assert row is not None,(short,n,'not retrieved')
            w=paragraph(row,needle)
            if positive:
                w['role']='structural_or_program_context'
                rs[ix]['witnesses'].append(w)
                rs[ix]['supporting_top20_chunk_ids']=sorted({w['chunk_id'] for w in rs[ix]['witnesses']})
            else: rs[ix]['review_context_not_positive_evidence'].append(w)
        value=all(r['status']=='supported' for r in rs)
        missing=[r['requirement_id'] for r in rs if r['status']!='supported']
        out.append(dict(id=c['id'],category=c['category'],question=c['question'],A_frozen=c['A'],B20=value,
            requirements=rs,B_reason='Todos los requisitos obligatorios tienen soporte concreto.' if value else
                'No hay soporte completo para '+', '.join(missing)+'. No se permite respuesta global parcial.',
            missing_requirement_ids=missing,review_scope='Only this frozen Top20; Freeze1 gold used as rubric, not as extra evidence.',
            reviewer='assistant_offline_semantic_review; pending human confirmation',
            full_top20_review_artifact='freeze2_human_review.md',
            miss_diagnosis=dict(primary='gold evidence absent from Top20',
                secondary='evidence present but incomplete',
                missing_gold_chunk_ids=sorted({w['chunk_id'] for r in c['gold_requirements'] for w in r['witnesses'] if w['chunk_id'] not in byid}),
                rank_of_absent_gold=None,rank_beyond_20_not_measured=True) if c['A'] and not value else None))
    assert len(out)==50
    save(BASE/'b20_adjudication.json',dict(schema_version='reserved_v2.B20.v1',
        dataset_role='INDEPENDENT_BENCHMARK',production_approved=False,generation_executed=False,
        frozen_top20_sha256=sha(BASE/'retrieval_top20.json'),
        top20_frozen_at_utc=topfreeze['frozen_at_utc'],adjudicated_at_utc=datetime.now(timezone.utc).isoformat(),
        definition='B20=true iff every mandatory requirement is concretely supported by the frozen eligible Top20. Explicit supported negation is allowed; thematic similarity is insufficient.',
        corpus_consulted_during_adjudication=False,model_outputs_consulted=False,
        method='Explicit assistant review notes with exact retrieved text/offset validation; not automatic gold-ID presence matching.',
        cases=out))
    return out

if __name__=='__main__': build()
