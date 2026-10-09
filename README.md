# RAG Plan Estonia: Fase 1

Pipeline local de extracción, normalización y chunking estructural. No utiliza
LLM, embeddings, bases vectoriales, servicios cloud ni interfaz. GPT Luna queda
como preferencia para generación futura; aquí no se integra ningún proveedor.
El PDF original y CONTEXT.md permanecen sin cambios.

## Instalar y ejecutar (PowerShell, Python 3.12)

Desde la raíz del repositorio:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/ingest.py documents/PlanEstonia.pdf --target-tokens 500 --overlap-tokens 75
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts/validate_ingestion.py
```

No es necesario activar el entorno. Las dependencias directas y transitivas están
fijadas. La instalación y la primera descarga del vocabulario público de tiktoken
requieren conexión; las ejecuciones posteriores usan su caché local. No requieren
API keys ni envían contenido del documento a un servicio. En Linux/macOS crear
el entorno con `python3.12 -m venv .venv` y usar `.venv/bin/python`.

## Archivos y salidas

```text
config/ingestion.json       Parámetros de extracción y chunking
config/pdf_overrides.json   Transcripciones, geometría y asociaciones revisadas
config/ocr_reference.json   Referencia visual de evaluación; fuera del corpus
scripts/extraction.py       Páginas, geometría, títulos, listas y tablas
scripts/normalization.py    Normalización conservadora
scripts/chunking.py         Límites estructurales, tokens, overlap y hashes
scripts/ingest.py           CLI, validaciones, estadísticas y salidas
scripts/validate_ingestion.py Verificación del corpus y métricas actualizadas
scripts/ocr_evaluate.py     OCR selectivo opcional en entorno aislado
scripts/score_ocr.py        Evaluación de candidatos contra referencia visual
tests/test_pipeline.py     Pruebas unitarias y aceptación del PDF completo
tests/test_corrections.py   Regresiones de los hallazgos auditados
data/pages.jsonl            Todas las páginas, incluso sin texto nativo
data/chunks.jsonl           Chunks con procedencia, tokens y SHA-256
data/chunks_preview.md      Inspección manual legible
data/ingestion_report.json  Estadísticas y diagnóstico detallado
```

Las salidas se regeneran con el comando de ingestión y se pueden versionar.
La carpeta `.venv`, temporales y cachés quedan ignorados. Las pruebas requieren
haber generado `data/`; incluyen una segunda ingestión completa en un directorio
temporal y comparan los cuatro archivos byte por byte.

## Auditoría y procedencia

`pages.jsonl` guarda una línea por página física, empezando en 1, con:

- `raw_text`: resultado original de `pdfplumber.extract_text()`, sin limpieza.
- `normalized_text`: unión ordenada de bloques reconstruidos; conserva saltos
  entre bloques y filas Markdown. Incluye títulos transcritos, identificados.
- `has_extractable_text`: estado original; no cambia al añadir una transcripción.
- `blocks`: `id`, `page`, `bbox`, `origin`, `content_type` y `text`. Los tipos son
  heading, paragraph, list, table, caption y note. Las tablas incluyen celdas,
  límites de columnas y coordenadas de filas. Los títulos visuales tienen
  `origin=visual_transcription` y `bbox=null`, sin coordenadas inventadas.
- Transformaciones, elementos de margen retirados y advertencias con regiones.

Cada chunk conserva los metadatos mínimos de CONTEXT.md, lista exacta `pages`,
`source_block_ids`, `source_spans`, tipos de contenido y advertencias. Los spans
narrativos son offsets de caracteres `[char_start, char_end)` sobre el texto del
bloque normalizado; los de tablas usan índices de fila desde 0 y señalan cabecera
repetida. Las filas conservan su página aunque una tabla cruce varias páginas.
La sección/subsección es contexto estructural; no añade páginas de encabezados
lejanos a las fuentes. Solo se citan los bloques efectivamente incluidos.

SHA-256 del documento = hash de los bytes originales. `chunk_sha256` = SHA-256
del JSON UTF-8 canónico (claves ordenadas, sin espacios de serialización) de
`document_sha256`, `text`, `section`, `subsection`, `program`, `program_heading_id`
y `source_spans` (esquema v2). No incorpora
fecha, ruta de salida, índice, conteo de tokens ni el propio hash. El reporte
también registra hashes de configuración/overrides y versiones de extracción.
Los overrides están vinculados al SHA-256 del PDF; una versión diferente falla
antes de extraerse hasta que se revise la configuración.

## Reglas y decisiones técnicas

- Python 3.12, pdfplumber 0.11.9 y tiktoken 0.12.0. `cl100k_base` es la unidad
  reproducible de medición; no se afirma que sea el tokenizer de Luna.
- Objetivo 500, techo flexible 650, overlap hasta aproximadamente 75 tokens.
  Las secciones pequeñas se conservan pequeñas. Los títulos cierran la unidad
  anterior; las tablas se agrupan aparte con subsección en metadatos.
- Párrafos completos primero; para párrafos extensos se divide por oraciones y
  finalmente palabras. El overlap usa oraciones completas que caben en 75; puede
  ser cero. No cruza encabezados ni introduce filas de tabla como prosa.
- Un salto de página no fuerza un nuevo chunk; los bloques de cada página siguen
  separados para auditoría. Tablas contiguas se concatenan solo con cabeceras
  idénticas y límites de columnas coincidentes dentro de 2 puntos PDF.
- Filas indivisibles que excedan el techo se conservan y se advierten. El texto
  incluido y cualquier cabecera repetida cuentan en `token_count`.
- Normalización NFC, espacios y guiones blandos; se eliminan glifos de espacio
  con avance físico cero. No se corrigen ortografía, tildes ausentes, cifras ni
  contradicciones presentes en el documento. Tres uniones de espacios de la
  tabla de p. 50 están verificadas visualmente y registradas con el texto previo
  por celda en `transformations`; no se restauran diacríticos por conjetura.
- Encabezados por negrita, tamaño y patrones; líneas en negrita partidas se
  reúnen antes de clasificarse. Es una heurística, no un etiquetado semántico
  perfecto. La vista Markdown permite revisar el resultado.
- Solo se retira texto de margen repetido en al menos 10 páginas dentro del 8%
  superior/inferior. Notas y fuentes no se eliminan por tener letra pequeña.
- Imágenes decorativas se identifican por bytes SHA-256 y posición repetidos en
  al menos 10 páginas; otras imágenes se registran sin interpretar. Los ocho
  títulos principales transcritos se verificaron visualmente. No se transcriben
  los lemas completos de las portadas ni se interpreta el contenido de gráficos.

## Tablas: límites explícitos

La reconstrucción requiere celdas reales y límites de filas/columnas consistentes,
cabeceras completas y ausencia de glifos que atraviesen columnas. Se toleran las
subdivisiones de relleno del encabezado solo cuando las columnas del cuerpo están
determinadas por la geometría y sus textos de cabecera no cruzan esos límites.
No se usan estrategias basadas en alineación de palabras para adivinar columnas.

Las regiones revisadas de pp. 32, 131, 142 y 150 usan límites explícitos de celdas
verificados contra el PDF. La continuación de p. 55 hereda la cabecera solo si
la tabla precedente, su cabecera y su geometría coinciden con la revisión. Se
rechaza una cuadrícula revisada si un glifo cruza sus límites; tampoco se vuelve
a aceptar automáticamente ese mismo candidato con una cabecera inferida.

Si hay celdas combinadas ambiguas, cabeceras ausentes o geometría inconsistente,
se conserva el texto por líneas, sin asignar celdas ni valores a columnas. Los
bloques y chunks se marcan como regiones de tabla sin estructura confiable. Los
chunks afectados tienen `relational_eligible=false`: es una restricción del
contrato de datos que cualquier consumidor posterior deberá respetar.
Los candidatos de una sola columna también se consideran inciertos: pueden ser un
recuadro o una tabla mal detectada. Solo el recuadro narrativo revisado de p. 50
se identifica explícitamente como tal.

Por ello, completar la ejecución no equivale a recuperar todas las tablas con
estructura correcta: el reporte enumera las pendientes. En particular, varias
tablas legales y presupuestarias requieren revisión adicional antes de usarse
como evidencia de relaciones entre columnas. Esto es diagnóstico de Fase 1,
no implementación de evaluación del retrieval ni de una fase posterior.

## Experimentos de tamaño

```powershell
.\.venv\Scripts\python.exe scripts/ingest.py documents/PlanEstonia.pdf --target-tokens 800 --overlap-tokens 75 --output-dir tmp/chunks-800
```

Al cambiar el objetivo mediante CLI, el techo se escala a 1,3 veces el objetivo,
salvo que se indique `--max-tokens`. No se ejecutan comparaciones de retrieval.
Configuraciones inválidas fallan antes de extraer: `0 <= overlap < target <= max`.

## Inspección

Abrir `data/chunks_preview.md` y `data/ingestion_report.json`. Para auditoría
detallada, localizar el bloque indicado por `source_block_ids` en `pages.jsonl`
y contrastar su página física en el PDF. No hay commits ni automatizaciones cloud.

## Correcciones y OCR selectivo

Estado actual: [data/phase1_corrections.md](data/phase1_corrections.md).
Comparación local de OCR: [data/ocr_evaluation.md](data/ocr_evaluation.md).
Los candidatos de `data/ocr/` están separados de `pages.jsonl` y `chunks.jsonl`;
ninguno se incorporó a la ingestión. Las dependencias OCR son opcionales y están
aisladas de `.venv`; consulte el informe para reproducir la prueba.

Los chunks conservan el programa y su bloque de título incluso dentro de
subsecciones. La tabla demográfica de p. 14 incluye su nota de interpolación y
los spans de ambos bloques. La continuidad verificada pp. 49–50 usa un espacio
entre fragmentos y mantiene offsets y páginas separados. Advertencias de página
incluyen `severity`, `category` y `status`; el reporte separa transformaciones
aplicadas de cobertura pendiente. La ausencia de datos en imágenes informativas
de pp. 7, 9 y 10 también se propaga a los chunks relacionados.
