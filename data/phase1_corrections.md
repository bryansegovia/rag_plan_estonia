# Fase 1: correcciones y validación

Fecha: 2026-10-09. Se implementaron las correcciones sustentadas en la auditoría y se regeneraron las cuatro salidas principales, además de las muestras representativas. El PDF y `CONTEXT.md` conservan sus hashes originales. No hubo commits ni implementación de embeddings, base vectorial o LLM.

**Dictamen: todavía no recomiendo el cierre completo de la Fase 1.** Los defectos críticos de las regiones expresamente señaladas están corregidos y probados. Persisten diacríticos degradados en la capa nativa, otras regiones tabulares sin revisión suficiente y datos informativos en imágenes. El OCR evaluado no alcanza fidelidad suficiente para incorporarlos automáticamente.

## Estado por hallazgo

| Hallazgo | Estado | Evidencia actual |
| --- | --- | --- |
| F01 | Resuelto | Páginas 54–55: cabecera original y 12 filas de datos, incluidas las dos de la continuación. `chunk-000146`, 379 tokens, páginas [54,55]. |
| F02 | Resuelto | Los 32 marcadores son headings. Ningún chunk mezcla estados de programa. Programas 3 y 5 reconocidos en páginas 77 y 95. |
| F03 | Resuelto en las cuatro regiones solicitadas; otras regiones limitadas | Tablas de pp. 32, 131, 142 superior y 150 reconstruidas a partir de límites revisados; filas, cifras y asociaciones verificadas. Los demás bloques inciertos conservan `relational_eligible=false`. |
| F04 | Resuelto | `chunk-000031`, 155 tokens, incluye tabla demográfica y nota completa de interpolación, con spans de ambos bloques. |
| F05 | Parcial | Tres uniones de palabras en celdas de p.50 verificadas y aplicadas. PyMuPDF alternativo ensayado; no corrige diacríticos narrativos. No se restauraron tildes por conjetura. |
| F06 | Resuelto | El énfasis de p.3 pertenece al párrafo; desaparece la subsection espuria. La oración completa aparece en `chunk-000004` y en el overlap de `chunk-000005`. |
| F07 | Evaluado, pendiente de cobertura | OCR local probado en cuatro regiones de pp.7,9,10. Cero bloques OCR incorporados; limitaciones de imágenes informativas propagadas a chunks. |
| F08 | Resuelto en el límite verificado | `chunk-000128`, páginas [49,50], contiene `del Cuerpo de Agentes con el COESCOP` sin doble salto; conserva ambos spans. |
| F09 | Resuelto | Advertencias con severity, category y status; reporte separado por applied/unresolved. Una limitación registrada no equivale automáticamente a un defecto del texto. |

Los IDs de la auditoría previa describen el corpus anterior y pueden haber cambiado. `quality_audit.md` y `phase1_delivery.md` quedan identificados como históricos. Las métricas originales se conservan en [quality_metrics_before_corrections.json](quality_metrics_before_corrections.json); las actuales, en [quality_metrics.json](quality_metrics.json).

## Correcciones implementadas y evidencia

### Cabecera y continuidad tabular

La continuación de página 55 usa las dos filas completas como datos. Su `table.header_source` apunta al bloque de la tabla de página 54. La herencia exige página precedente, bbox revisado, cabecera esperada y límites de columnas compatibles. Un encabezado distinto se rechaza; no se usa automáticamente la primera fila de la continuación como sustituto.

Las cuadrículas revisadas se guardan en `config/pdf_overrides.json`, ligado al SHA-256 del PDF. Se leen caracteres de las celdas geométricas, sin transcribir su contenido. Si un glifo cruza un límite de fila o columna, se conserva la región sin estructura fiable. Un candidato rechazado de esa región no puede ser aceptado de nuevo por el detector genérico. La revisión de bordes permite ignorar subdivisiones de relleno que el detector confundía con celdas reales.

### Asociaciones entre columnas

Se contrastaron las cuatro páginas renderizadas con los límites y el contenido extraído:

- **Página 32:** siete columnas y diez zonas. Calderón conserva `11 | 165 | 2.517 | +2,40% | SI | 2 / 0`. Quitumbe conserva `8 (por diferencia)` en la columna de muertes violentas. No se recalculó ese valor ni se restauró la tilde que falta en el nombre extraído.
- **Página 131:** tres columnas y trece filas jurídicas. En `chunk-000312`, `COOTAD, art. 87, lit. a)` conserva la atribución normativa en «Qué dice»; `Base de todas las ordenanzas del plan` queda exclusivamente en «Qué habilita en este plan». No se modificaron citas ni referencias de la fuente.
- **Página 142, tabla superior:** seis columnas y cinco filas. El título y la instrucción de edición situados encima se conservan fuera de la cuadrícula. TOTAL conserva `$929,858,336 | $1,023,697,616 | $93,839,280 | 10.1%` en sus columnas. La tabla inferior previamente correcta permanece sin cambios en sus filas.
- **Página 150:** seis columnas y seis filas. `chunk-000354` contiene:

```text
| TOTAL | 992,92 – 1.208,92 | 1.348,15 – 1.495,15 | 2.341,07 – 2.704,07 | 1,24 – 1,36 | 2,24 – 2,36 |
```

La cabecera es `Eje | Aporte municipal | Terceros | Total | Multiplicador de apalancamiento | Ratio de cobertura`. El párrafo inmediatamente anterior en el PDF está vinculado y se copia con cada fragmento tabular: conserva la unidad «millones de dólares» y el periodo 2027–2031. No se alteraron cifras ni rangos. La evidencia de cabecera y procedencia pertenece a los bloques y chunks del JSONL; no se infirió mediante semejanza numérica.

Quedan **63 candidatos rechazados**, incluidos candidatos anidados y el recuadro narrativo verificado de p.50; no son 63 tablas distintas. Hay **29 chunks con cobertura relacional limitada**. Los bloques inciertos se originan en pp. **31, 33–35, 42, 49, 132–137, 145–147**. Algunos chunks incluyen contexto de p.41; por eso el conjunto de páginas de chunks limitados es ligeramente mayor. Se conserva todo el texto disponible, las coordenadas y el diagnóstico. La marca es un contrato de datos; aún no existe un consumidor de retrieval que aplique esa restricción.

### Programas, notas y párrafos

El patrón explícito `Programa <número> ·` y sus variantes de separador identifica encabezados independientemente de la cursiva. Cada cambio vacía la unidad anterior y no hereda overlap. `program` y `program_heading_id` conservan el contexto aun cuando aparezcan subtítulos internos. La validación recorre todos los bloques y comprueba que cada chunk pertenezca a un único estado de programa.

La nota de página 14 está tipada como `note`, enlazada en ambas direcciones con la tabla y repetida con ella cuando se emite un fragmento tabular. Incluye la aclaración completa de que 2026 es una interpolación, no una cifra directamente publicada por el INEC.

El falso título de página 3 y la continuidad pp.49–50 usan excepciones puntuales verificadas. No se generalizó una regla que uniera cualquier énfasis o cualquier salto de página. Los offsets siempre corresponden a bloques normalizados de cada página; la unión de presentación añade un espacio entre spans y registra `continues_block_id`.

### Experimento de extracción F05

Se comparó la extracción de PyMuPDF 1.28.2, local y sin OCR, en pp.3,5,50. En p.50 reconoce `Monopolio natural`, `cuya` y `que`, concordantes con la imagen. En p.3 todavía devuelve `pequen a resen a historica`, y en p.5 `Nuestra vision`. Por ello se descartó cambiar globalmente el extractor: no demuestra una recuperación general de diacríticos y modifica agrupaciones y orden.

Se aplicaron únicamente `nat ural → natural`, `cuy a → cuya` y `q ue → que` en las celdas revisadas de p.50. `transformations.reviewed_whitespace_joins` conserva texto previo y posterior, fila y columna. Una validación exige igualdad de caracteres al excluir espacios. Las cifras permanecen idénticas. La evidencia experimental completa está en `ocr/native_extraction_experiment.json`. La reparación de diacríticos sigue pendiente; no se usó corrección lingüística automática.

## Resultados y verificación

| Métrica | Antes | Después |
| --- | ---: | ---: |
| Páginas | 159 | 159 |
| Chunks | 376 | 381 |
| Bloques | 1.631 | 1.598 |
| Tablas aceptadas | 17 | 21 |
| Tokens mínimo / máximo | 2 / 637 | 2 / 637 |
| Tokens promedio | 264,46 | 261,35 |
| Tokens mediana | 249,5 | 248 |
| Marcadores de programa sin heading | 2 | 0 |
| Chunks con tabla incierta | 35 | 29 |
| Bloques OCR en corpus | 0 | 0 |

Las ocho páginas sin texto nativo siguen registradas: **1,6,36,39,58,130,140,151**. Las transcripciones de títulos no cambian `has_extractable_text`. No se corrigió la discrepancia original de Calderón entre páginas 13 y 121.

**37 pruebas aprobadas en 38,795 s:** las 20 existentes, con la prueba de región incierta trasladada de la p.131 ya resuelta a la p.132 aún incierta, y 17 regresiones nuevas. Incluyen cabecera heredada incompatible, glifos que atraviesan bordes, filas y rangos concretos, límites de los 32 programas, nota completa, énfasis, continuación, uniones verificadas y propagación de cobertura. Se vuelven a extraer las tablas previamente aceptadas con el método original y se comparan sus filas: ninguna cambia, salvo las tres uniones expresamente revisadas de p.50 y la continuación corregida de p.55, cubierta por su regresión específica.

La prueba de reproducibilidad ejecuta de nuevo el pipeline completo en un temporal y compara byte a byte `pages.jsonl`, `chunks.jsonl`, `chunks_preview.md` e `ingestion_report.json`. El resultado está en [test_results.txt](test_results.txt). `pip check` del entorno principal no detecta dependencias rotas.

`scripts/validate_ingestion.py` verifica independientemente hashes, tokens, páginas, referencias, límites de programa y reconstrucción exacta del texto de **todos los 381 chunks**, incluidas notas y uniones multipágina. También comprueba cobertura de cada carácter no blanco y cada fila, reextracción de raw_text, coordenadas y multiconjuntos de caracteres nativos. No detectó incidencias. Esta conservación no certifica las relaciones de las regiones todavía inciertas ni las tildes visibles ausentes de la capa nativa.

Se amplió el hash determinista a **esquema v2** para incluir `program` y `program_heading_id` junto a documento, texto, sección/subsección y spans. Los hashes cambian de forma esperada; el reporte identifica el esquema y los hashes de configuración. No incluyen tiempos de ejecución ni resultados OCR.

## Instalación y ejecución

Desde la raíz, en PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/ingest.py documents/PlanEstonia.pdf --target-tokens 500 --overlap-tokens 75
.\.venv\Scripts\python.exe -m unittest discover -s tests -v *> data/test_results.txt
.\.venv\Scripts\python.exe scripts/validate_ingestion.py
```

Para OCR opcional, seguir [ocr_evaluation.md](ocr_evaluation.md). La ingestión normal no necesita instalar ninguna dependencia OCR.

## Archivos de esta revisión

- Modificados: `scripts/extraction.py`, `scripts/chunking.py`, `scripts/ingest.py`, `config/pdf_overrides.json`, `tests/test_pipeline.py`, `README.md` y las salidas de ingestión/muestras/pruebas.
- Nuevos: `tests/test_corrections.py`, `scripts/validate_ingestion.py`, `scripts/ocr_evaluate.py`, `scripts/score_ocr.py`, `requirements-ocr.txt`, `config/ocr_reference.json`, este informe, `ocr_evaluation.md`, el snapshot de métricas anteriores y las evidencias de `data/ocr/`.
- `quality_metrics.json` contiene las métricas actuales; los informes anteriores están identificados como históricos para evitar confundir sus IDs con los actuales.

## Qué falta para cerrar

1. Revisar por riesgo las tablas restantes de contenido jurídico y financiero; estructurarlas solo con evidencia geométrica suficiente o aceptar explícitamente su exclusión de respuestas relacionales.
2. Resolver o aceptar de forma explícita la cobertura de datos rasterizados de pp.7,9,10. Las pruebas OCR actuales no justifican incorporarlos automáticamente; las etiquetas correctas de p.7 podrían servir de ayuda a una transcripción revisada, conservando unidades y periodo.
3. Investigar diacríticos nativos mediante correspondencias de fuente o transcripciones acotadas verificadas. No adoptar una restauración general especulativa.

La capa nativa corregida puede seguir inspeccionándose localmente. El cierre completo permanece pendiente de esas limitaciones; no se avanzó a ninguna fase posterior.
