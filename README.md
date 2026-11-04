# Plan Estonia para Quito

Aplicación de consulta documental basada en **Retrieval-Augmented Generation (RAG)**. Permite explorar propuestas y contrastar las respuestas con fragmentos y páginas del documento original. La arquitectura separa recuperación, generación, validación y presentación para mantener trazabilidad sobre la información publicada.

## Características principales

- Consultas en lenguaje natural sobre las propuestas para Quito.
- Respuestas con enlaces a las páginas del PDF y fragmentos citados.
- Selección breve de propuestas y detalle ampliado para contrastar el contexto.
- Abstención cuando no hay evidencia suficiente y tratamiento diferenciado de errores del servicio.
- Consultas asíncronas con persistencia, sesiones e idempotencia.

## Vista del proyecto

Interfaz de consulta del Plan Estonia:

![Interfaz de consulta](docs/images/interfaz.png)

Respuesta con acceso a las fuentes del documento:

![Respuesta con fuentes](docs/images/respuesta-fuentes.png)

![Respuesta con fuentes](docs/images/respuesta-fuentes-2.png)

Ejemplo de abstención ante una consulta ajena al documento:

![Abstención por falta de evidencia](docs/images/abstencion.jpg)

## Arquitectura

```mermaid
flowchart TD
    UI[HTML · CSS · JavaScript] --> API[API Python · sesiones e idempotencia]
    API --> JOBS[Cola de consultas · SQLite]
    JOBS --> RET[Recuperación híbrida]
    DOC[PDF · fragmentos y metadatos] --> EMB[BGE-M3 · embeddings densos]
    EMB --> Q[Qdrant]
    DOC --> BM[BM25 · índice léxico]
    Q --> RET
    BM --> RET
    RET --> RRF[RRF · fusión de rankings]
    RRF --> CE[Cross-encoder · reranking local]
    CE --> CTX[Top10 · contexto documental]
    CTX --> GEN[Gemini · requisitos y selección de evidencia]
    GEN --> VAL[Validación de citas, offsets y cifras]
    VAL --> PRES[Presentación extractiva o abstención]
    PRES --> UI
```

Los embeddings y el reranking se ejecutan localmente. La generación recibe el contexto seleccionado y la evidencia estructurada. La presentación se mantiene separada para ajustar longitud y legibilidad sin alterar las fuentes validadas.

## Tecnologías

**Python** concentra el procesamiento documental, la búsqueda y la integración con el modelo generativo. **HTML, CSS y JavaScript** componen una interfaz sin framework, centrada en consultas y lectura de fuentes. **Qdrant**, desplegado mediante Docker con almacenamiento persistente, mantiene el índice vectorial; **SQLite** conserva el estado de las consultas asíncronas.

## Recuperación de información

El documento se organiza en fragmentos con metadatos de página, sección y programa. Los embeddings densos se calculan con **BAAI/bge-m3**, un modelo multilingüe con vectores de **1024 dimensiones**. Esta representación permite recuperar contenido relacionado aunque la pregunta no reproduzca las palabras del documento. Se utiliza su modalidad densa, sin asumir que todas las capacidades de BGE-M3 estén activadas.

La búsqueda combina recuperación vectorial con **BM25**, que aporta coincidencia léxica para nombres y términos específicos. **Reciprocal Rank Fusion (RRF)** combina las posiciones de ambas búsquedas. Después, el cross-encoder multilingüe **mmarco-mMiniLMv2-L12-H384-v1** reordena candidatos evaluando conjuntamente la pregunta y cada fragmento.

Se consideran hasta 50 candidatos antes de seleccionar **Top10** para la generación. Esto permite ampliar la búsqueda sin trasladar todo ese contexto al modelo generativo. Para consultas generales sobre ejes del plan, los encabezados verificados delimitan el ámbito y la selección favorece la diversidad entre programas.

## Generación con evidencia

La integración con **Gemini** utiliza dos etapas: identificar los requisitos de la pregunta y seleccionar evidencia para responderlos mediante una salida estructurada. La validación comprueba identificadores, referencias, posiciones de texto, correspondencia literal y consistencia de cifras antes de publicar una respuesta.

Las citas se vinculan a fragmentos originales mediante offsets y hashes. Las listas territoriales que agrupan varias medidas se descomponen en unidades de evidencia más precisas, conservando su procedencia. Así se puede citar una intervención sin incorporar automáticamente otras medidas del mismo párrafo.

En las consultas generales, la presentación construye una selección extractiva breve a partir de afirmaciones validadas y mantiene disponible el detalle ampliado. La reducción de repeticiones se realiza después de la validación, sin una llamada adicional al modelo. Si la evidencia resulta insuficiente, el sistema puede abstenerse.

## Estado de las consultas

La API procesa solicitudes como trabajos asíncronos con una cola acotada y un trabajador serial. Las claves de idempotencia evitan duplicar inferencias al repetir una solicitud; las sesiones restringen el acceso a sus resultados. SQLite conserva el estado de los trabajos y permite distinguir interrupciones del servicio de respuestas sin evidencia.

El frontend presenta propuestas, fuentes por página y fragmentos citados. Los errores de disponibilidad y cuota se traducen a mensajes comprensibles, separados de las abstenciones documentales.

## Decisiones y evaluación

Top10 se mantuvo tras revisar regresiones que no dependían únicamente del número de fragmentos: también intervenían la delimitación temática, el contexto estructural y la granularidad de las citas. Corregir esas etapas permitió mejorar la pertinencia sin aumentar automáticamente el contexto enviado al modelo.

La evaluación combina pruebas automatizadas de contratos, integridad, recuperación y presentación con revisión manual de preguntas habituales. Las citas verificables aportan trazabilidad, pero no garantizan por sí solas pertinencia o exhaustividad; por eso se revisan también el alcance de las respuestas, las omisiones y las abstenciones.

## Pruebas y resultados

La revisión del 2 de noviembre de 2026 incluyó **ocho preguntas distintas y tres repeticiones tras corregir problemas**, sobre seguridad, transporte, empleo, trámites, salud mental, vivienda, impuestos y una consulta ajena al plan.

| Comprobación | Resultado observado |
| --- | --- |
| Pruebas automatizadas | 32 aprobadas, verificadas nuevamente el 4 de noviembre de 2026 |
| Consultas de la tanda | 11 finalizadas sin errores de API o cuota observados |
| Problemas iniciales | Mezclas temáticas y omisiones en empleo, salud mental y vivienda |
| Repeticiones tras corregirlos | Mejor pertinencia y cobertura en esos tres casos |
| Consulta sobre pasaporte | Abstención ante información ajena al documento |
| Trazabilidad | Revisión de citas y offsets contra fragmentos originales |

Los ajustes finales de presentación se reprodujeron sobre las respuestas guardadas. Estos resultados corresponden a una muestra pequeña con revisión manual, no a un benchmark independiente ni a una medición global de exactitud. Los intentos iniciales defectuosos se conservaron y no se cuentan como éxitos semánticos.
