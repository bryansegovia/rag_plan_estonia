# Auditoría de calidad de la Fase 1

> Auditoría histórica previa a las correcciones. Los IDs y cifras siguientes describen la versión anterior del corpus; consulte `phase1_corrections.md` para el estado actual.

Fecha: 2026-10-09. Documento: `documents/PlanEstonia.pdf`, 159 páginas físicas. SHA-256: `728f71eca1e3b926c129dfad1ceb7b755098e1870f05bc6360f3bc54af8ed357`.

**Dictamen: no cerrar todavía la Fase 1.** La trazabilidad estructural y la reproducibilidad pasan, pero se confirmaron tres hallazgos críticos que afectan la interpretación de tablas o los límites temáticos. No se modificaron el pipeline, sus configuraciones, las salidas de ingestión ni el PDF. Las correcciones siguientes son propuestas, no cambios aplicados. No se implementaron embeddings, base vectorial ni integración con LLM.

## Alcance y método

Se revisaron `CONTEXT.md`, `data/phase1_delivery.md`, `data/ingestion_report.json`, `pages.jsonl`, `chunks.jsonl`, `chunks_preview.md`, `representative_chunks.jsonl` y el resultado anterior de pruebas. También se inspeccionaron los scripts, las configuraciones y las pruebas para explicar las causas observadas.

La comprobación automática cubrió las 159 páginas, los 1.631 bloques y los 376 chunks. Se volvió a extraer la capa textual del PDF para contrastarla con `raw_text`. Se verificaron hashes, conteos de tokens, referencias, coordenadas, cobertura de bloques y reconstrucción del contenido desde `source_spans`.

La comparación visual utilizó páginas renderizadas del PDF y una muestra **intencional**, seleccionada por contenido y riesgo: 41 páginas y 47 chunks. Incluye todas las 17 regiones aceptadas como tabla, revisando estructura, cabeceras y celdas seleccionadas; no constituye una comprobación exhaustiva de cada celda. Incluye narrativa, listas, tablas rechazadas, imágenes informativas, títulos transcritos, continuaciones y el chunk de mayor tamaño. No se extrapola una tasa de error a las páginas no inspeccionadas visualmente.

Páginas comparadas visualmente: **3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15, 32, 41, 42, 44, 47, 48, 49, 50, 52, 54, 55, 56, 67, 68, 77, 78, 80, 94, 95, 96, 97, 121, 122, 131, 138, 141, 142, 150 y 155**. Todos los números de página de este informe son físicos, comenzando en 1.

El manifiesto completo de los 47 chunks y las 17 regiones de tabla está en [quality_metrics_before_corrections.json](quality_metrics_before_corrections.json), junto con los hashes de los 18 archivos de entrada auditados. Los prefijos `chunk-` y los ceros iniciales se omiten únicamente en las tablas resumidas siguientes.

## Métricas y comprobaciones

| Métrica | Resultado |
| --- | ---: |
| Páginas del PDF / registros en pages.jsonl | 159 / 159 |
| Bloques nativos / transcripciones visuales | 1.623 / 8 |
| Chunks / referencias source_spans | 376 / 1.856 |
| Chunks multipágina | 88 |
| Chunks con overlap distinto de cero | 73 |
| Tokens mínimo / máximo | 2 / 637 |
| Tokens promedio / mediana | 264,46 / 249,5 |
| Chunks menores de 100 tokens | 102 |
| Chunks compuestos únicamente por headings | 56 |
| Bloques table aceptados / chunks table | 17 / 15 |
| Candidatos de tabla rechazados / páginas afectadas | 72 / 20 |
| Chunks con unstructured_table_region | 35 |
| Hallazgos de esta auditoría: crítico / medio / bajo | 3 / 4 / 2 |

Los 72 candidatos rechazados incluyen candidatos superpuestos o insuficientes; **no equivalen a 72 tablas distintas ni a 72 fallos confirmados**. Del mismo modo, los 102 chunks pequeños y los 56 chunks solo con título no son automáticamente errores: pueden ser unidades válidas. El objetivo de 500 tokens no es un mínimo.

Se verificó lo siguiente sin incidencias:

- Todas las páginas están registradas y numeradas consecutivamente. Las ocho sin texto nativo siguen explícitas: **1, 6, 36, 39, 58, 130, 140 y 151**. Las transcripciones de títulos no cambian ese estado.
- Los 376 chunks tienen hashes deterministas válidos, tokens consistentes, contenido no vacío y referencias existentes a sus páginas y bloques. Sus 1.856 spans permiten reconstruir exactamente el texto almacenado, incluidos los fragmentos de párrafo y las filas de tabla. Ningún bloque queda sin representación.
- Las coordenadas de bloques nativos están dentro de sus páginas. Las transcripciones visuales están diferenciadas de la extracción nativa; no se presentan como texto extraído.
- La reextracción nativa de las 159 páginas coincide con `raw_text`. Se conservan separadamente texto original y normalizado.
- Al comparar el contenido nativo antes y después de normalizar, no hay diferencias en los multiconjuntos de dígitos, ni de caracteres no blancos tras NFC y excluir los separadores invisibles previstos. Para tablas se usan sus celdas originales, evitando contar el Markdown añadido.
- Los conteos del reporte coinciden con los datos; el preview contiene el texto de todos los chunks y los registros de `representative_chunks.jsonl` son copias exactas del JSONL principal.

Estas verificaciones acreditan integridad respecto de la **capa textual almacenada**, no fidelidad semántica respecto de la página visible: conservar todos los caracteres no garantiza conservar su orden, relaciones entre columnas, tildes visibles o información contenida en imágenes. Reconstruir una tabla desde su esquema almacenado tampoco demuestra que su cabecera sea correcta.

## Hallazgos con evidencia

Se considera **crítico** un error que puede atribuir contenido al programa equivocado o alterar asociaciones tabulares relevantes; **medio**, una pérdida de contexto, cobertura o legibilidad con impacto localizado; **bajo**, un problema de presentación o diagnóstico que conserva el significado principal. Son nueve hallazgos, no nueve chunks afectados ni un censo completo de defectos visuales.

### F01 — Crítico: una fila de datos se convierte en cabecera

**Origen:** páginas 54–55; `p054-b006`, `p055-b001`; chunks `chunk-000146` y `chunk-000147`.

La tabla de indicadores de la página 54 tiene cabecera `Indicador | Línea base declarada | Dirección` y diez filas de datos. Continúa en la página 55 con dos filas adicionales, sin repetir la cabecera. La extracción toma la primera de esas dos filas como nueva cabecera. El texto completo de `chunk-000147` es:

```text
| Pérdida anual de patrimonio natural | 2.694 ha/año (2013-2022) | Baja |
| --- | --- | --- |
| Hectáreas de páramo y bosque bajo contrato de conservación remunerada | 41.000 ha (FONAG-EPMAPS) de 420.091 | Sube |
```

`p055-b001.table.header` contiene el primer indicador y `rows` solo el segundo. El chunk tiene `warnings: []`. Los caracteres sobreviven, pero la primera fila pierde su rol de dato y la tabla adquiere una cabecera sin sentido. También impide reconocer ambas partes como la misma tabla por igualdad de cabeceras.

**Corrección propuesta:** distinguir detección de celdas de detección de cabecera. Para esta continuación, verificar alineación de columnas, contexto y tabla precedente antes de heredar la cabecera. Si esa evidencia no basta, conservar la región sin imponer roles y advertirlo. Prueba de aceptación: las páginas 54–55 aportan **12 filas de datos**, bajo la cabecera original, sin promover indicadores a cabecera.

### F02 — Crítico: títulos de programa omitidos y cinco chunks mal contextualizados

**Origen:** `p077-b008` y `p095-b008`, visualmente títulos en cursiva:

```text
Programa 3 · Quito sin perder el tiempo Congestion, gestion del transito y tiempos de desplazamiento
Programa 5 · Quito crece sin destruirse Suelo, expansion urbana y ecosistemas
```

Ambos bloques se clasifican como `paragraph`. Entre los 32 marcadores literales de programa detectados, estos dos no son `heading`. La lógica de encabezados depende de patrones limitados y de negrita, por lo que no reconoce estas variantes.

| Chunks | Páginas | subsection almacenado | Contenido del programa nuevo |
| --- | --- | --- | --- |
| 195, 196 | 77–78 | Programa 2 · Quito cubierto y conectado | Programa 3 |
| 229, 230, 231 | 94–97 | Programa 4 · Quito se vuelve verde de verdad Verde urbano, aire y clima | Programa 5 |

Los chunks 195 y 229 cruzan además el límite entre el programa anterior y el siguiente. Los cinco carecen de advertencias. Esto puede contaminar búsquedas por programa y recuperar respuestas de una sección equivocada pese a que las páginas de origen sean correctas.

**Corrección propuesta:** reconocer los marcadores explícitos de programa independientemente de cursiva/negrita, conservando título, subtítulo y jerarquía. Cortar el chunk y el overlap en ese límite. Verificar los 32 marcadores del corpus, sin limitarse a renombrar los cinco chunks: los que mezclan programas requieren recomposición.

### F03 — Crítico: texto de tablas rechazadas entrelaza columnas

**Origen confirmado:** página 131, chunks `chunk-000311`/`chunk-000312`; página 150, `p150-b010`, `chunk-000349`. También se observan problemas de orden de lectura en página 32 y en la tabla superior de página 142.

El rechazo conservador evita inventar una matriz de celdas, pero el fallback lineal incorpora columnas distintas a la misma oración. En la tabla jurídica de página 131, el texto de «Qué dice» y el de «Qué habilita en este plan» quedan entrelazados, por ejemplo:

```text
COOTAD, art. 87, lit. a) Atribucion del Concejo Metropolitano de ejercer la Base de todas las ordenanzas del plan
facultad normativa mediante ordenanzas, acuerdos y
resoluciones...
```

`Base de todas las ordenanzas del plan` corresponde a la columna de aplicación al plan; no forma parte de la descripción de la atribución normativa. El orden extraído mezcla ambos sentidos.

En la tabla presupuestaria de página 150, `chunk-000349` conserva esta fila:

```text
TOTAL 992,92 – 1.208,92 1.348,15 – 2.341,07 – 1,24 – 1,36 2,24 – 2,36
1.495,15 2.704,07
```

La comparación visual permite distinguir los intervalos: aporte municipal **992,92–1.208,92**, terceros **1.348,15–1.495,15**, total **2.341,07–2.704,07**, multiplicador **1,24–1,36** y ratio **2,24–2,36**. En el texto lineal, dos extremos quedan aislados en la línea siguiente. Preservar cifras no preserva estas asociaciones.

La advertencia `unstructured_table_region` sí llega a estos chunks. Hay 35 chunks con esa advertencia; no se afirma que todos presenten el mismo defecto ni que las páginas jurídicas 132–137 se hayan verificado visualmente en esta muestra.

**Corrección propuesta:** priorizar las regiones verificadas de páginas 131 y 150, y después revisar las demás regiones de riesgo. Separar celdas o columnas únicamente cuando límites y alineación reales lo permitan, con revisión de filas completas contra el PDF. Cuando siga habiendo ambigüedad, conservar texto y geometría como evidencia incompleta y explicitar que no es fiable para responder relaciones entre columnas. No deducir correspondencias por el orden de números ni declarar resuelto el problema solo por incluir una advertencia.

### F04 — Medio: una nota indispensable queda separada de su tabla

**Origen:** página 14; `p014-b005`/`p014-b006`; `chunk-000031` (89 tokens) y `chunk-000032` (66).

El primero contiene la fila `2026* | 2.873.000`. El segundo, clasificado como `paragraph`, contiene íntegramente:

```text
* El valor de 2026 no es una cifra publicada directamente por el INEC; se obtuvo por interpolación lineal entre los valores oficiales de 2024 y 2030 (~17.610 hab./año). Se resalta para distinguirlo de los datos oficiales.
```

Ambos tienen trazabilidad, pero no una asociación explícita tabla–nota. Recuperar solo la tabla puede presentar una interpolación como dato oficial.

**Corrección propuesta:** reconocer esta nota por su marcador y proximidad, clasificarla como `note` y vincularla al bloque de tabla. Incluir el caveat con el chunk tabular o establecer una dependencia explícita para su futura recuperación conjunta. La evidencia justifica esta asociación concreta, no fusionar arbitrariamente bloques pequeños.

### F05 — Medio: degradación de palabras y diacríticos

**Origen:** páginas 3 y 5, narrativa; página 50, `p050-b006`, `chunk-000131`.

La imagen del PDF muestra palabras completas y acentuadas donde la capa extraída presenta formas como `pequena resena historica` o `vision`. En la tabla de página 50 quedan `Monopolio nat ural`, `cuy a` y `q ue`, en vez de palabras continuas visibles en el PDF. La normalización elimina separadores invisibles y mejora parte del texto, pero no soluciona todos estos casos.

La pérdida de diacríticos ya se observa en el texto nativo de estos ejemplos; no hay evidencia de que el normalizador esté eliminando indiscriminadamente tildes correctas. La conservación de caracteres entre raw y normalized no puede recuperar un carácter que ya fue extraído de forma incorrecta.

**Corrección propuesta:** comparar localmente otra estrategia de extracción o agrupación geométrica sobre estos ejemplos antes de adoptarla. Permitir únicamente reparaciones justificadas por geometría o transcripciones puntuales verificadas, con procedencia y hash. No restaurar tildes ni unir palabras mediante correcciones lingüísticas generales. Añadir ejemplos verificados de palabras y nombres a las pruebas, preservando cifras.

### F06 — Medio: énfasis en negrita se interpreta como título

**Origen:** página 3; `p003-b006`/`p003-b007`; `chunk-000004` y `chunk-000005`.

El chunk 4 termina `...recordar quiénes somos y`. El siguiente comienza `lo que podemos llegar a ser.` y usa esa frase como subsection. La comparación visual muestra una continuación de la misma oración, con énfasis en negrita, no una nueva sección temática. La falsa cabecera crea un corte sin continuidad y metadatos poco útiles.

**Corrección propuesta:** combinar evidencia de separación vertical, continuidad de oración e indentación para diferenciar títulos de énfasis. Probar específicamente este párrafo. No eliminar todos los chunks de título ni aumentar artificialmente los pequeños hasta 500 tokens: el título transcrito de página 6 y otras unidades breves son válidos.

### F07 — Medio: datos informativos en imágenes fuera del corpus textual

**Origen:** páginas 7, 9 y 10; chunks `chunk-000013`, `chunk-000016`, `chunk-000017`.

La revisión visual confirma un gráfico de homicidios en página 7, gráficos de pobreza en página 9 y una tabla de indicadores laborales en página 10 cuyos datos internos no aparecen como bloques de texto. Se conserva parte de la narrativa circundante, pero no equivale a extraer las series o la tabla. Es una limitación del alcance aprobado sin OCR, no una pérdida introducida por normalización.

Las páginas tienen `image_content_not_extracted`; los chunks mencionados tienen `warnings: []`. Así, un consumidor de chunks puede desconocer que falta evidencia informativa cercana. Las 12 páginas con esa advertencia también incluyen elementos decorativos o separadores: no se clasifican todas como pérdida de datos.

**Corrección propuesta:** distinguir imágenes informativas de decorativas y conservar una marca de cobertura incompleta con página/región, propagada a los chunks relacionados. Para incorporar cifras, usar solo transcripciones visuales completamente verificadas, incluidos unidades, periodos y leyendas. Mantener el alcance sin OCR; si esos datos se dejan fuera, documentar y aceptar explícitamente esa cobertura antes del cierre.

### F08 — Bajo: continuación entre páginas conserva un corte artificial

**Origen:** páginas 49–50; `chunk-000128` (225 tokens).

```text
...La armonizacion del marco legal del Cuerpo

de Agentes con el COESCOP...
```

La frase continúa en la página siguiente. El contenido y la sección son correctos; el doble salto conserva una separación de párrafo que no corresponde a la oración.

**Corrección propuesta:** unir la presentación de continuaciones solo cuando la evidencia sintáctica y geométrica sea suficiente, manteniendo spans separados por página. No cambiar los 88 chunks multipágina en bloque. El máximo, `chunk-000290` (páginas 121–122, 637 tokens), conserva contexto territorial de Calderón y no necesita recortarse solo para acercarse a 500.

### F09 — Bajo: advertencias de limpieza y riesgos pendientes se mezclan

Hay advertencias en 157 páginas, pero 149 registran `zero_width_spaces_removed`, una transformación ya aplicada. Otras registran transcripción revisada (8), ausencia de texto nativo (8), imágenes no extraídas (12) o candidatos de tabla rechazados (20). Estas categorías se superponen.

**Corrección propuesta:** separar informaciones de transformación, limitaciones de cobertura y problemas semánticos pendientes, con estado de revisión. Conservar el historial original. Contar páginas advertidas como páginas defectuosas sobreestimaría el problema y ocultaría los críticos sin advertencia, F01 y F02.

## Casos útiles y límites de interpretación

| Muestra | Observación comprobada |
| --- | --- |
| 33–34, página 15 | Narrativa conservada; unidades de 446 y 213 tokens compatibles con el objetivo flexible. |
| 26, páginas 11–13; 28, páginas 13–14 | Tablas multipágina con cabeceras y procedencia conservadas; revisión de estructura y filas seleccionadas. |
| 111, 118, 123, 138, 144, 150, 151, 333 | Otras tablas aceptadas revisadas contra sus páginas; su aceptación no elimina el defecto específico de F01 ni el de palabras de F05. |
| 175, páginas 67–68; 290, páginas 121–122 | Continuaciones temáticas válidas; el segundo es el máximo de tokens. |
| 334, página 142 | Nota breve de 33 tokens: ejemplo de pequeño válido, no motivo para forzar una mezcla. |
| 103–104, páginas 41–42; 125, página 49; 332, páginas 141–142 | Regiones con advertencias revisadas; mantener diagnóstico conservador y revisar geometría antes de estructurar. |

Existe una discrepancia **del documento original**: la tabla de página 13 muestra 250.877 habitantes para Calderón, mientras la narrativa de página 121 muestra 250.077. Ambos valores están presentes en sus respectivas páginas y se conservaron. No se propone corregirlos ni unificarlos durante la ingestión: la trazabilidad debe permitir reconocer la discrepancia de la fuente.

La revisión no mide precisión de retrieval, recall, calidad de embeddings ni respuestas de un modelo; esas evaluaciones requieren fases posteriores. Tampoco certifica contenido rasterizado no transcrito ni ausencia de defectos en todas las celdas y páginas no revisadas visualmente.

## Pruebas ejecutadas

Desde la raíz del proyecto, en PowerShell:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Resultado real de esta auditoría: **20 pruebas, 31,883 segundos, OK; cero fallos y cero errores**. Incluye ejecutar de nuevo el pipeline completo en un directorio temporal y comparar byte a byte las cuatro salidas principales con las existentes. No se regeneraron las salidas publicadas en `data/`.

Las pruebas actuales comprueban integridad y reproducibilidad, pero no detectan la fila promovida a cabecera, los títulos de programa en cursiva, la dependencia de notas ni los datos ausentes en imágenes. Su aprobación no contradice los hallazgos visuales. No se añadieron pruebas ni se corrigió código en esta auditoría.

## Recomendaciones priorizadas para cerrar la Fase 1

1. **Prioridad 1 — resolver F01 y F02.** Añadir regresiones basadas en páginas 54–55, 77–78 y 94–97; corregir roles de tabla y límites de programas, regenerar y verificar que desaparezcan la falsa cabecera y los cinco contextos erróneos. Conservar los hashes originales como referencia y recalcular los de las nuevas salidas.
2. **Prioridad 1 — resolver o delimitar F03 con evidencia.** Verificar manualmente las asociaciones jurídicas de página 131 y los intervalos financieros de página 150. Aplicar reconstrucción únicamente sustentada en geometría. Si persiste ambigüedad, establecer un estado explícito de región no apta para respuestas relacionales y aceptar la cobertura limitada; no presentarla como tabla fiel. Revisar después los demás candidatos rechazados por riesgo, sin asumir que todos necesitan reparación.
3. **Prioridad 2 — asegurar contexto y cobertura.** Asociar la nota de interpolación de página 14 (F04), corregir el falso corte verificado de página 3 (F06) y hacer visible la falta de datos de imágenes informativas (F07). Toda transcripción adicional debe quedar verificada y diferenciada del texto nativo.
4. **Prioridad 2 — ensayar mejoras locales de extracción para F05.** Adoptarlas solo si la comparación visual demuestra mejoras en los casos señalados sin alterar cifras, tablas o límites correctos. Evitar normalización lingüística especulativa.
5. **Prioridad 3 — mejorar continuaciones y diagnóstico (F08–F09).** Conservar unidades pequeñas naturales y procedencia multipágina. Separar problemas pendientes de transformaciones ya realizadas.

Para el cierre, volver a ejecutar las pruebas existentes y las regresiones propuestas, repetir la revisión visual de las regiones modificadas, verificar la trazabilidad completa y documentar las limitaciones que se acepten. **No se recomienda avanzar a embeddings antes de resolver los defectos críticos o delimitar explícitamente la cobertura de las regiones ambiguas.**
