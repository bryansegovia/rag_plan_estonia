# Evaluación local de OCR selectivo

Fecha: 2026-10-09. Se probaron herramientas locales sobre **cuatro regiones** del PDF original: gráfico de homicidios de p.7, dos gráficos de pobreza de p.9 y tabla laboral de p.10. No se ejecutó OCR sobre las 159 páginas ni se sustituyó texto nativo. **Ningún resultado OCR se incorporó a `pages.jsonl` o `chunks.jsonl`.**

## Método y trazabilidad

`scripts/ocr_evaluate.py` renderiza las regiones a 300 dpi, RGB sin transparencia, usando PyMuPDF. Las coordenadas físicas en puntos PDF están en `REGIONS` y se conservan en cada JSON, junto con SHA-256 del documento e imagen, motor, origen `ocr_candidate` y `verified_for_ingestion=false`. Los candidatos Tesseract incluyen palabras y coordenadas trasladadas a la página. PP-StructureV3 conserva además su resultado completo, polígonos y scores originales; sus coordenadas internas son píxeles de la imagen recortada, convertibles con factor 72/300 y el origen del bbox.

La referencia visual de `config/ocr_reference.json` contiene los once años y once valores impresos de p.7, seis etiquetas seleccionadas de cada gráfico de p.9 y las veinte celdas numéricas de p.10 con sus filas y columnas. En p.9 se verifican las primeras y últimas etiquetas de las tres series centrales, no las bandas de confianza. Es una muestra explícita, no una tasa de exactitud de todas las palabras o series.

`scripts/score_ocr.py` cuenta coincidencias exactas de etiquetas, sin cambiar comas por puntos, reparar dígitos ni interpolar. Para la tabla compara valores por posición de celda. **Reconocer una etiqueta no equivale a identificar su serie o asociarla a un periodo**: no se generaron series automáticamente, no se interpretaron bandas ni se infirieron valores sin etiqueta. Los resultados verificables están en [ocr/verified_metrics.json](ocr/verified_metrics.json).

## Herramientas y configuración reales

- **Tesseract integrado en PyMuPDF 1.28.2:** `Pixmap.pdfocr_tobytes(language="spa+eng", tessdata=...)`. Se descargaron únicamente los archivos públicos `spa.traineddata` y `eng.traineddata` de `tesseract-ocr/tessdata_fast`; sus hashes están en `ocr/environment.json`. El motor integrado funcionó sin instalar un ejecutable Tesseract en PATH. No se expone aquí una versión separada del motor embebido. La documentación explica el uso de Pixmap RGB y la capa OCR generada: [PyMuPDF OCR](https://pymupdf.readthedocs.io/en/latest/recipes-ocr.html).
- **PaddleOCR 3.7.0 / PaddlePaddle 3.3.1 / PaddleX 3.7.2, PP-StructureV3:** CPU, dos threads, español, MKLDNN desactivado. Se activó reconocimiento de tablas y se desactivaron orientación, rectificación, sellos, fórmulas, detección adicional de regiones e interpretación de gráficos. No se utilizó PaddleOCR-VL, PP-ChatOCR ni un LLM. La API y los módulos configurables se documentan en [PP-StructureV3](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/PP-StructureV3.html). Los modelos se descargaron para inferencia local; no se llamó a una API remota para procesar el documento.

Las dependencias se instalaron en `tmp/ocr-env`, separado de `.venv`. `requirements-ocr.txt` fija las dependencias principales y `ocr/environment.lock.txt` registra el freeze completo. Algunas dependencias transitivas son SDK de terceros; no se utilizaron ni se configuraron credenciales o servicios de pago. La ingestión principal conserva sus dependencias originales.

## Resultados de reconocimiento

| Región / prueba | Tesseract | PP-StructureV3 |
| --- | --- | --- |
| p.7: años impresos | 11/11 exactos | 11/11 exactos en OCR bruto |
| p.7: cifras impresas sobre barras | 11/11 exactas | 11/11 exactas en OCR bruto |
| p.9: pobreza, seis etiquetas seleccionadas | 1/6 exacta | 0/6 exactas |
| p.9: pobreza extrema, seis etiquetas seleccionadas | 2/6 exactas | 2/6 exactas |
| p.10: celdas numéricas por posición | 12/20 con recortes manuales de celdas | 2/20 en HTML de tabla detectada |
| p.10: nombres de filas / cabeceras de periodo | 4/4 y 5/5 con recortes manuales | 4/4 y 5/5 |
| p.10: unidad «% respecto a la PEA» | Conserva % en recorte de cabecera | Omite % en HTML |

La comparación de p.10 distingue **dos métodos diferentes**: Tesseract recibió límites de celdas revisados manualmente; PP-StructureV3 detectó su tabla. No se atribuye a Tesseract capacidad automática de reconstrucción de tablas por ese resultado.

**Página 7:** ambos motores leen correctamente valores como `4.659`, `4.154` y los años. Tesseract también conserva el título y `Cifras del primer semestre de cada año`. El OCR bruto de Paddle contiene ese periodo, pero su salida de layout/Markdown lo omite y concatena algunas cifras y años. Por ello la evaluación usa `overall_ocr_res.rec_texts` para etiquetas, no el texto concatenado del layout. No se ingirió una tabla de años y valores.

**Página 9:** las líneas de gráficos interfieren con texto pequeño; aparecen vacíos, símbolos y decimales corruptos. Tesseract reconoce `13,8%` en el primer gráfico, pero produce errores como `37.4%` para una etiqueta visual `37,6%`. Paddle omite todas las seis etiquetas seleccionadas del primer gráfico. En el segundo, encontrar `19,7%` no demuestra recuperar la serie completa ni distinguir las bandas.

**Página 10, imagen completa:** Tesseract devuelve principalmente `Resumen`, la frase introductoria y `EEES`; no recupera la matriz numérica. Se ensayó binarización Otsu y eliminación de líneas largas: el resultado quedó vacío, por lo que se descartó ese preprocesamiento.

**Página 10, treinta recortes de celdas:** Tesseract mejora a 12/20 valores exactos, pero deja vacíos y reconoce `17,1` donde la celda visible es `17,7`. La geometría manual conserva posiciones, pero no arregla el reconocimiento. El resultado está en `p010-tesseract-cells.json`.

**Página 10, PP-StructureV3:** detecta una matriz de cinco filas por seis columnas, incluidos encabezados, pero el HTML contiene, por ejemplo, `65. -`, `65, I`, `35,`, `7` y celdas vacías. Solo `65,3` y `19,5` coinciden con sus posiciones numéricas esperadas. La estructura aparente no garantiza fidelidad. Los errores por celda están enumerados en `verified_metrics.json`.

## Tiempo, recursos y dependencias

Equipo: Windows 11, Python 3.12.1, CPU AMD64, 8 núcleos físicos / 16 lógicos, RAM total aproximada 15,41 GiB. Inferencia en CPU. No es un benchmark controlado: parte de la ejecución coincidió con pruebas e ingestión. Los tiempos incluyen renderizado y escritura de evidencia por región; la inicialización se informa aparte. RSS se muestreó cada 100 ms en el proceso de evaluación, sin medir memoria del sistema completo ni garantizar capturar cada pico.

| Medición | Tesseract vía PyMuPDF | PP-StructureV3 |
| --- | ---: | ---: |
| Inicialización medida | 0,010 s | 94,617 s, con descarga inicial de modelos |
| p.7 | 0,234 s | 68,940 s |
| p.9 gráfico superior | 0,806 s | 86,055 s |
| p.9 gráfico inferior | 0,529 s | 64,322 s |
| p.10 región completa | 0,197 s | 77,949 s |
| Total observado | 1,783 s | 391,918 s |
| Máximo RSS muestreado | 95,81 MiB | 1.388,71 MiB |

Los segundos CPU por región se guardan en los JSON de resumen. El entorno OCR completo ocupa aproximadamente **1.108,41 MiB** y los modelos descargados en la caché de Paddle **827,32 MiB**; son tamaños de archivos medidos en este equipo, no una comparación aislada de requisitos mínimos de ambos motores. Las imágenes fuente informativas son de 790×406 (p.7), 573×322 y 635×282 (p.9), y 620×285 píxeles (p.10). Renderizar a 300 dpi amplía esos rasterizados, pero no añade detalle original.

Las variantes de p.10 se ensayaron por separado y no están incluidas en el total base Tesseract. Sus tiempos medidos están en sus JSON; el valor de memoria de la variante por celdas es RSS al terminar, no pico muestreado.

## Reproducción

Desde la raíz, PowerShell:

```powershell
py -3.12 -m venv tmp/ocr-env
tmp/ocr-env/Scripts/python.exe -m pip install -r requirements-ocr.txt
New-Item -ItemType Directory -Force tmp/tessdata | Out-Null
Invoke-WebRequest https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/spa.traineddata -OutFile tmp/tessdata/spa.traineddata
Invoke-WebRequest https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata -OutFile tmp/tessdata/eng.traineddata
tmp/ocr-env/Scripts/python.exe scripts/ocr_evaluate.py --engine tesseract --cell-experiment
tmp/ocr-env/Scripts/python.exe scripts/ocr_evaluate.py --engine paddle
.\.venv\Scripts\python.exe scripts/score_ocr.py
```

El lock completo permite conservar las versiones transitivas observadas. Verificar los hashes de los traineddata contra `environment.json`, pues la rama pública `main` puede cambiar. Los modelos de Paddle usan su caché local; sus nombres y hashes de archivos se conservan en `model_manifest.json`. Las mediciones dependen del equipo y de si ya existe la caché. La variante descartada de eliminación de líneas conserva imagen y JSON como evidencia exploratoria; no es una opción de producción.

## Recomendación

**No incorporar OCR automático al pipeline definitivo con estas configuraciones.** Para este documento y esta muestra, Tesseract vía PyMuPDF resulta más adecuado como asistente ligero de revisión de etiquetas claras, particularmente p.7. PP-StructureV3 tiene un costo local mayor y su HTML tabular no mejora la fidelidad de cifras de p.10; no se recomienda añadirlo como dependencia de ingestión.

La recomendación está limitada a estas imágenes, modelos y parámetros: no afirma que un motor sea superior en cualquier PDF. Conservar el experimento aislado. Si se decide completar contenido visual, revisar manualmente cada asociación, valor, periodo, unidad y leyenda y registrar una transcripción verificable ligada al hash y región original. En p.9 y p.10 las salidas probadas no justifican poblar datos sin esa revisión. F07 permanece pendiente de cobertura y el cierre completo de la Fase 1 sigue pendiente.
