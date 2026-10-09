> Entrega histórica anterior a la auditoría y las correcciones. Sus métricas y ejemplos describen la versión inicial. Estado actual: [phase1_corrections.md](phase1_corrections.md).

# Entrega de Fase 1

Pipeline local ejecutado sobre las 159 páginas. Sin commits ni implementación de fases posteriores.

## Instalación, ejecución y pruebas

Desde la raíz del repositorio en PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/ingest.py documents/PlanEstonia.pdf --target-tokens 500 --overlap-tokens 75
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Resultado de pruebas

20 pruebas aprobadas (33,252 s). `pip check`: No broken requirements found.
La prueba de reproducibilidad ejecutó nuevamente el pipeline completo y comparó byte por byte las cuatro salidas.

## Estructura de archivos creados

```text
.gitignore
README.md
requirements.txt
config/
  ingestion.json
  pdf_overrides.json
scripts/
  extraction.py
  normalization.py
  chunking.py
  ingest.py
tests/
  test_pipeline.py
data/
  pages.jsonl
  chunks.jsonl
  chunks_preview.md
  ingestion_report.json
  representative_chunks.jsonl
  phase1_delivery.md
  test_results.txt
```

El entorno `.venv` y las imágenes temporales de revisión en `tmp/pdfs` quedan ignorados por Git.

## Resumen de ingestion_report.json

| Métrica | Resultado |
| --- | --- |
| Páginas procesadas | 159 |
| Chunks | 376 |
| Tokens mínimo | 2 |
| Tokens máximo | 637 |
| Tokens promedio | 264.46276596 |
| Tokens mediana | 249.5 |
| Tablas con estructura aceptada | 17 |
| Páginas con advertencias | 157 |
| Chunks sin páginas | 0 |
| Chunks vacíos | 0 |
| Chunks sobre el techo de 650 tokens | 0 |

El mínimo de 2 tokens corresponde al título transcrito «Marco legal»; no es un chunk vacío.

SHA-256 del PDF: `728f71eca1e3b926c129dfad1ceb7b755098e1870f05bc6360f3bc54af8ed357`.

Tipos de bloque: `{"heading": 266, "list": 156, "paragraph": 1144, "table": 17, "note": 47, "caption": 1}`.

## Páginas con advertencias

1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132, 133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 151, 152, 153, 155, 156, 157, 158, 159

Equivalentemente: **1–88, 90–153, 155–159**. Las únicas páginas sin advertencias son 89 y 154.
Las advertencias incluyen limpieza ya aplicada; no todas indican fallos pendientes.

| Advertencia | Número de páginas | Páginas |
| --- | --- | --- |
| image_content_not_extracted | 12 | 1, 6, 7, 9, 10, 36, 39, 58, 130, 138, 140, 151 |
| no_extractable_text | 8 | 1, 6, 36, 39, 58, 130, 140, 151 |
| reviewed_heading_transcription | 8 | 1, 6, 36, 39, 58, 130, 140, 151 |
| table_candidates_rejected | 20 | 31, 32, 33, 34, 35, 42, 49, 50, 131, 132, 133, 134, 135, 136, 137, 142, 145, 146, 147, 150 |
| zero_width_spaces_removed | 149 | 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 37, 38, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 131, 132, 133, 134, 135, 136, 137, 138, 139, 141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 152, 153, 155, 156, 157, 158, 159 |

## Páginas sin texto extraíble

1, 6, 36, 39, 58, 130, 140, 151

Las ocho páginas permanecen en pages.jsonl con raw_text vacío y has_extractable_text=false. Sus títulos principales transcritos aparecen por separado en bloques visual_transcription. El estado nativo no se altera.

## Tablas y candidatos problemáticos

17 tablas se reconstruyeron con geometría aceptada. Se rechazaron 72 candidatos detectados: 51 de una sola columna o recuadro, 15 con celdas combinadas ambiguas, 4 con geometría de filas ambigua, 1 sin cabecera completa y 1 recuadro narrativo verificado. Los candidatos pueden ser regiones anidadas de una misma tabla; 72 no significa 72 tablas distintas.

| Página | Motivos y cantidad de candidatos |
| --- | --- |
| 31 | single_column_or_frame: 1 |
| 32 | ambiguous_merged_cells: 1; single_column_or_frame: 2 |
| 33 | ambiguous_row_geometry: 1 |
| 34 | ambiguous_merged_cells: 1 |
| 35 | ambiguous_row_geometry: 1; single_column_or_frame: 5 |
| 42 | ambiguous_merged_cells: 1; ambiguous_row_geometry: 2; single_column_or_frame: 3 |
| 49 | missing_header_cells: 1 |
| 50 | verified_narrative_frame: 1 |
| 131 | ambiguous_merged_cells: 1; single_column_or_frame: 3 |
| 132 | ambiguous_merged_cells: 1; single_column_or_frame: 7 |
| 133 | ambiguous_merged_cells: 1; single_column_or_frame: 13 |
| 134 | single_column_or_frame: 5; ambiguous_merged_cells: 1 |
| 135 | ambiguous_merged_cells: 2; single_column_or_frame: 3 |
| 136 | ambiguous_merged_cells: 2; single_column_or_frame: 2 |
| 137 | ambiguous_merged_cells: 1; single_column_or_frame: 4 |
| 142 | ambiguous_merged_cells: 1 |
| 145 | single_column_or_frame: 1 |
| 146 | single_column_or_frame: 1 |
| 147 | ambiguous_merged_cells: 1; single_column_or_frame: 1 |
| 150 | ambiguous_merged_cells: 1 |

Cada candidato tiene bbox y acción en ingestion_report.json. Se conserva texto por líneas; no se han inferido asignaciones entre columnas. Los chunks de regiones inciertas incluyen unstructured_table_region.
La p. 50 tiene además espacios residuales como «nat ural» y «cuy a» en celdas aceptadas; se conservan sin corrección especulativa. El recuadro sobre el regulador municipal está revisado y se conserva como narración.
Revisión visual realizada: separadores 1, 6, 36, 39, 58, 130, 140 y 151; muestras de tablas 11, 31, 32, 42, 50, 131 y 142. Revisión de extracción de las tablas 11–14 y 50 mediante las pruebas.

## Decisiones técnicas adicionales a CONTEXT.md

- Python 3.12; versiones directas y transitivas fijadas en requirements.txt.
- cl100k_base como referencia de conteo, sin asumir equivalencia con Luna.
- Techo flexible de 650 tokens para objetivo 500; escalado 1,3× al cambiar objetivo por CLI.
- Overlap de oraciones completas de hasta aproximadamente 75 tokens; puede ser cero.
- Tablas como chunks propios con contexto en section/subsection; continuaciones solo por cabecera y geometría coincidentes.
- Títulos principales visualmente transcritos y recuadro narrativo de p. 50 declarados en overrides vinculados al SHA-256 del PDF.
- Eliminación geométrica de espacios de ancho cero; no se restauran tildes ausentes ni se corrigen palabras por conjetura.
- Pies/encabezados por repetición en márgenes; imágenes decorativas por igualdad de bytes y posición, no solo tamaño.
- Hash por chunk sobre texto, documento y procedencia canónicos; offsets de caracteres y filas para auditoría.
- Se preservan títulos muy pequeños como unidades válidas; 500 tokens no es mínimo.
- Luna registrado como preferencia futura en README; CONTEXT.md no se modifica.

## Cinco chunks copiados de chunks.jsonl

Los siguientes registros reproducen todos los campos y valores del archivo original; solo se indenta el JSON para facilitar lectura. representative_chunks.jsonl conserva las cinco líneas originales exactamente.

### Narrativo: chunk-000033 — páginas [15] — 446 tokens

```json
{
  "id": "chunk-000033",
  "document": "PlanEstonia.pdf",
  "document_sha256": "728f71eca1e3b926c129dfad1ceb7b755098e1870f05bc6360f3bc54af8ed357",
  "page_start": 15,
  "page_end": 15,
  "pages": [
    15
  ],
  "section": "I. Diagnóstico del Distrito Metropolitano de Quito",
  "subsection": "Presupuesto Municipal y finanzas.",
  "chunk_index": 33,
  "text": "Presupuesto Municipal y finanzas.\n\nDe conformidad con el Presupuesto aprobado el día 09 de diciembre de 2025 mediante Ordenanza PMU no 013-2025 se puede hacer un resumen de lo siguiente:\n\nEl presupuesto aprobado para el ejercicio Economico 2026, por un monto total de USD 1.041.860.027,62 (mil cuarenta y un millones de dolares) tiene un incremento de USD 39,7 millones (+3,96%) frente a los USD 1.004,17 millones aprobados para 2025.\n\nEn relacion con el presupuesto aprobado para el presente ano fiscal, es necesario senalar las fuentes de los recursos a ser utilizados. Los ingresos tributarios propios apenas representan el 30% del presupuesto total (USD 312,7 millones), una participacion menor a la de 2025. En terminos nominales, la recaudacion de impuestos proyectada incluso cae levemente: de USD 238,3 millones en 2025 a USD 222,9 millones proyectados en 2026. Mientras tanto, el aporte del Gobierno Central crece en 30,8 millones de dolares mas que en 2025. Esta cifra no debe ser minimizada ya que tiene un dato revelador, Quito recauda menos por su cuenta y depende cada vez mas de las transferencias del Estado central para sostener su presupuesto.\n\nLa deuda de la ciudad (gastos financieros mas amortizacion) aumenta de USD 84,5 millones (8,44% del presupuesto en 2025) a USD 93,4 millones (8,97% del presupuesto en 2026). Esta situacion financiera se encuentra plenamente ligada con el gasto proyectado en Obras Publicas para 2026, ya que el mismo cae de 138,0 millones de dolares a 78,5 millones de dolares, caída sustancial de presupuesto respecto del ano anterior.",
  "token_count": 446,
  "content_types": [
    "heading",
    "paragraph"
  ],
  "source_block_ids": [
    "p015-b001",
    "p015-b002",
    "p015-b003",
    "p015-b004",
    "p015-b005"
  ],
  "source_spans": [
    {
      "block_id": "p015-b001",
      "page": 15,
      "char_start": 0,
      "char_end": 33
    },
    {
      "block_id": "p015-b002",
      "page": 15,
      "char_start": 0,
      "char_end": 151
    },
    {
      "block_id": "p015-b003",
      "page": 15,
      "char_start": 0,
      "char_end": 246
    },
    {
      "block_id": "p015-b004",
      "page": 15,
      "char_start": 0,
      "char_end": 725
    },
    {
      "block_id": "p015-b005",
      "page": 15,
      "char_start": 0,
      "char_end": 419
    }
  ],
  "overlap_tokens": 0,
  "warnings": [],
  "chunk_sha256": "de5a4d10e34d9e54acdfeacfd0f76303120a42909125be8a92459e7b5e4e87ea"
}
```

### Tabla: chunk-000024 — páginas [11] — 92 tokens

```json
{
  "id": "chunk-000024",
  "document": "PlanEstonia.pdf",
  "document_sha256": "728f71eca1e3b926c129dfad1ceb7b755098e1870f05bc6360f3bc54af8ed357",
  "page_start": 11,
  "page_end": 11,
  "pages": [
    11
  ],
  "section": "I. Diagnóstico del Distrito Metropolitano de Quito",
  "subsection": "Resumen general",
  "chunk_index": 24,
  "text": "| Ámbito | Población 2022 | % del DMQ |\n| --- | --- | --- |\n| Urbano (32 parroquias) | 1.776.364 | 66.3% |\n| Rural (33 parroquias) | 903.358 | 33.7% |\n| Total DMQ (65 parroquias) | 2.679.722 | 100% |",
  "token_count": 92,
  "content_types": [
    "table"
  ],
  "source_block_ids": [
    "p011-b011"
  ],
  "source_spans": [
    {
      "block_id": "p011-b011",
      "page": 11,
      "row_indices": [
        0
      ],
      "header_repeated": true
    },
    {
      "block_id": "p011-b011",
      "page": 11,
      "row_indices": [
        1
      ],
      "header_repeated": true
    },
    {
      "block_id": "p011-b011",
      "page": 11,
      "row_indices": [
        2
      ],
      "header_repeated": true
    }
  ],
  "overlap_tokens": 0,
  "warnings": [],
  "chunk_sha256": "6b60feff098953b2e7271b85cd4feffb557240b438e28c1da45236a5f5e5de02"
}
```

### Multipágina: chunk-000128 — páginas [49, 50] — 225 tokens

```json
{
  "id": "chunk-000128",
  "document": "PlanEstonia.pdf",
  "document_sha256": "728f71eca1e3b926c129dfad1ceb7b755098e1870f05bc6360f3bc54af8ed357",
  "page_start": 49,
  "page_end": 50,
  "pages": [
    49,
    50
  ],
  "section": "III. Modelo de ciudad y modelo de gestión",
  "subsection": "Capa 2 · Autoridad y regulación — lo indelegable",
  "chunk_index": 128,
  "text": "Capa 2 · Autoridad y regulación — lo indelegable\n\nEs la capa que hoy esta sub financiada al 0,43% del presupuesto y la que este modelo refuerza sin ambiguedad. Comprende el Cuerpo de Agentes de Control Metropolitano, la Agencia Metropolitana de Transito, la Agencia Metropolitana de Control, la gestion de riesgos, el catastro, la planificacion territorial y la nueva funcion de regulacion economica de los servicios delegados.\n\nEl monopolio de la coercion administrativa, el registro de la propiedad y la norma no se delegan, no se concesionan y no se tercerizan. Se financian. La armonizacion del marco legal del Cuerpo\n\nde Agentes con el COESCOP, el plan de carrera, la escala salarial y las camaras corporales que el Ano 1 del Plan compromete son, en terminos de este modelo de gestion, la inversion de mayor prioridad del período.",
  "token_count": 225,
  "content_types": [
    "heading",
    "paragraph"
  ],
  "source_block_ids": [
    "p049-b008",
    "p049-b009",
    "p049-b010",
    "p050-b001"
  ],
  "source_spans": [
    {
      "block_id": "p049-b008",
      "page": 49,
      "char_start": 0,
      "char_end": 48
    },
    {
      "block_id": "p049-b009",
      "page": 49,
      "char_start": 0,
      "char_end": 377
    },
    {
      "block_id": "p049-b010",
      "page": 49,
      "char_start": 0,
      "char_end": 192
    },
    {
      "block_id": "p050-b001",
      "page": 50,
      "char_start": 0,
      "char_end": 212
    }
  ],
  "overlap_tokens": 0,
  "warnings": [],
  "chunk_sha256": "0ba682076a2460744903aaee58757d0fb7c4f9c6263173bbf1ef9020ef35a589"
}
```

### Máximo de tokens: chunk-000290 — páginas [121, 122] — 637 tokens

```json
{
  "id": "chunk-000290",
  "document": "PlanEstonia.pdf",
  "document_sha256": "728f71eca1e3b926c129dfad1ceb7b755098e1870f05bc6360f3bc54af8ed357",
  "page_start": 121,
  "page_end": 122,
  "pages": [
    121,
    122
  ],
  "section": "IV. Plan de trabajo plurianual",
  "subsection": "Calderón — «Ciudad completa»: la carrera contra el reloj demográfico",
  "chunk_index": 290,
  "text": "Calderón — «Ciudad completa»: la carrera contra el reloj demográfico\n\nEscala. 250.077 habitantes (9,97%) y el mayor crecimiento absoluto del Distrito: +104.496 habitantes (+64,3%) en un período intercensal. Cuatro habitantes por vivienda.\n\nQué le pasa. La poblacion crecio 64% y el empleo local no. Es la administracion zonal con mayor deficit de equipamiento social, cultural y deportivo por habitante, sin oferta de educacion superior y sin Metro. Los residentes gastan dos o mas horas diarias en traslados. Registro la mayor alza de incidentes de convivencia del Distrito en 2025 (+9,21%). Miles de lotes vendidos por lotizadores irregulares siguen sin escritura, con vivienda autoconstruida de dos a cuatro pisos sin revision estructural en zona sísmica.\n\nPor qué le pasa. Urbanizacion sin economía: el suelo se ocupo residencialmente sin reservas productivas ni centralidades. El costo de transporte funciona como impuesto regresivo al trabajo, especialmente para mujeres con doble jornada. Y el deficit de supervision adulta es estructural —geografía laboral—, no negligencia individual: sin contra jornada organizada, la calle educa.\n\nLa apuesta. Blindar la debilidad convirtiendola en fortaleza, y hacerlo simultaneamente. Un cuarto de millon de consumidores cautivos es demanda suficiente para una centralidad de empleo real. Es la intervencion mas urgente del Distrito.\n\nCompromisos concretos: Centralidad Calderon: centro cívico-comercial-productivo con polideportivo y ciudadela educativa tecnica sobre suelo municipal bajo alianza publico-privada a 30 anos, donde el privado construye y opera el componente comercial y el municipio paga por disponibilidad unicamente la parte social; adquisicion anticipada de suelo para cinco parques con contribucion de mejoras del corredor norte; operacion de título masivo con brigadas notariales y registrales, meta de 10.000 escrituras en tres anos; revision estructural voluntaria con sello de seguridad y microcredito de reforzamiento vía cooperativas; «Escuelas Abiertas» de contra jornada de 14:00 a 18:00 en veinte colegios existentes, operadas por ligas, iglesias y organizaciones bajo fondo concursable y pago por resultados; administracion zonal 100% digital como piloto replicable, con totems asistidos en centros comerciales populares; cluster textil de Carapungo con certificacion de talleres y ruedas de negocio; denominacion de origen y escuela-taller del mazapan; unidad de salud mental con tele consulta en la nueva centralidad.",
  "token_count": 637,
  "content_types": [
    "heading",
    "paragraph"
  ],
  "source_block_ids": [
    "p121-b005",
    "p121-b006",
    "p121-b007",
    "p121-b008",
    "p121-b009",
    "p122-b001"
  ],
  "source_spans": [
    {
      "block_id": "p121-b005",
      "page": 121,
      "char_start": 0,
      "char_end": 68
    },
    {
      "block_id": "p121-b006",
      "page": 121,
      "char_start": 0,
      "char_end": 168
    },
    {
      "block_id": "p121-b007",
      "page": 121,
      "char_start": 0,
      "char_end": 518
    },
    {
      "block_id": "p121-b008",
      "page": 121,
      "char_start": 0,
      "char_end": 380
    },
    {
      "block_id": "p121-b009",
      "page": 121,
      "char_start": 0,
      "char_end": 237
    },
    {
      "block_id": "p122-b001",
      "page": 122,
      "char_start": 0,
      "char_end": 1114
    }
  ],
  "overlap_tokens": 0,
  "warnings": [],
  "chunk_sha256": "4d4d4757905603342e11f4d953cfd35eed7efad7a12c12b199345550db4dcc90"
}
```

### Pequeño: chunk-000008 — páginas [5] — 88 tokens

```json
{
  "id": "chunk-000008",
  "document": "PlanEstonia.pdf",
  "document_sha256": "728f71eca1e3b926c129dfad1ceb7b755098e1870f05bc6360f3bc54af8ed357",
  "page_start": 5,
  "page_end": 5,
  "pages": [
    5
  ],
  "section": "PLAN ESTONIA",
  "subsection": "Visión:",
  "chunk_index": 8,
  "text": "Visión:\n\nNuestra vision de cara al corto, mediano y largo plazo es crear un sistema sostenible, responsable y amigable al ciudadano, para que, con la construccion de todos los actores propositivos de la sociedad, se puedan impulsar políticas que respeten los principios fundamentales del individuo, y a su vez, permitan el desarrollo de nuestro país.",
  "token_count": 88,
  "content_types": [
    "heading",
    "paragraph"
  ],
  "source_block_ids": [
    "p005-b002",
    "p005-b003"
  ],
  "source_spans": [
    {
      "block_id": "p005-b002",
      "page": 5,
      "char_start": 0,
      "char_end": 7
    },
    {
      "block_id": "p005-b003",
      "page": 5,
      "char_start": 0,
      "char_end": 341
    }
  ],
  "overlap_tokens": 0,
  "warnings": [],
  "chunk_sha256": "91b592381b864fabded2805a4be9f44f5ac5a7702fa91ac053932873a7d6ddb3"
}
```
