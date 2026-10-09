# CONTEXT.md --- RAG Plan Estonia

## 1. Objetivo del proyecto

Construir una aplicación web pública que permita consultar el documento
**PlanEstonia.pdf** mediante:

1.  Preguntas frecuentes (FAQ) con respuestas previamente preparadas y
    sin consumo de LLM.
2.  Preguntas libres mediante RAG (Retrieval-Augmented Generation).
3.  Respuestas estrictamente fundamentadas en el documento.
4.  Referencias a las páginas utilizadas como fuente.
5.  Acceso al PDF original desde la interfaz.

El documento será estable: no se contempla modificarlo durante la vida
inicial del proyecto.

------------------------------------------------------------------------

## 2. Documento fuente

Archivo principal:

`PlanEstonia.pdf`

El PDF tiene 159 páginas físicas según el archivo analizado.

En las primeras páginas se observa esta estructura:

-   Página 2: autores del Plan Estonia.
-   Páginas 3--4: "Carta a Quito".
-   Página 5: misión y visión.
-   Página 7: inicio de
    `I. Diagnóstico del Distrito Metropolitano de Quito`.
-   Páginas 7--10: diagnóstico nacional: inseguridad, economía, pobreza
    y mercado laboral.
-   Página 11: inicio del diagnóstico específico de Quito.
-   Páginas 11--14: ubicación, territorio, población, parroquias y
    proyecciones demográficas.
-   Página 15: presupuesto municipal y finanzas.

El documento contiene texto narrativo, encabezados, tablas, cifras,
gráficos y referencias. El pipeline de ingestión debe preservar la
página física de origen.

------------------------------------------------------------------------

## 3. Arquitectura objetivo

### Frontend

-   Angular.
-   Tailwind CSS.
-   Despliegue previsto en Cloudflare Pages.
-   Responsive.
-   Evitar estética genérica de interfaces generadas por IA: no abusar
    de degradados, tarjetas, sombras ni bordes excesivamente
    redondeados.

### Backend / API

-   Cloudflare Worker.
-   El frontend nunca debe contener claves privadas.
-   El Worker será responsable de:
    -   validar solicitudes;
    -   aplicar protección contra abuso;
    -   consultar embeddings;
    -   consultar Cloudflare Vectorize;
    -   construir el contexto del RAG;
    -   invocar el LLM;
    -   devolver respuesta y fuentes.

### Vector store

-   Cloudflare Vectorize.
-   Embeddings iniciales: `text-embedding-3-small`, 1536 dimensiones.
-   La elección debe quedar encapsulada para poder cambiar el
    proveedor/modelo posteriormente.

### Generación de respuestas

Proveedor inicial previsto: Gemini.

La integración del LLM debe implementarse mediante una
abstracción/provider para permitir sustituir Gemini por otro modelo sin
reescribir el pipeline RAG.

### Documento original

El PDF puede servirse como asset estático del frontend, evitando
almacenamiento adicional mientras el tamaño y las restricciones de Pages
lo permitan.

------------------------------------------------------------------------

## 4. Principios obligatorios del RAG

La precisión y trazabilidad tienen prioridad sobre respuestas creativas.

El sistema debe:

-   responder únicamente utilizando información recuperada del
    documento;
-   indicar claramente cuando el documento no contiene información
    suficiente;
-   no inventar propuestas, cifras, fechas, instituciones ni
    conclusiones;
-   devolver las páginas que sustentan la respuesta;
-   conservar metadatos suficientes para reconstruir la procedencia de
    cada fragmento;
-   permitir abrir el PDF original desde las referencias;
-   separar recuperación de generación;
-   facilitar pruebas del retrieval independientemente del LLM.

Una respuesta sin evidencia suficiente debe preferir una salida del
tipo:

> No encontré información suficiente en el documento para responder esa
> pregunta.

en lugar de completar información mediante conocimiento general del
modelo.

------------------------------------------------------------------------

## 5. Estrategia inicial de chunking

NO dividir el documento simplemente cada N caracteres.

Usar chunking sensible a la estructura:

1.  Detectar títulos y subtítulos.
2.  Mantener juntos párrafos relacionados.
3.  Evitar mezclar secciones conceptualmente distintas.
4.  Mantener tablas o bloques de datos con el contexto que permita
    interpretarlos.
5.  Conservar la página o rango de páginas.
6.  Cuando una sección sea demasiado grande, subdividirla.

Configuración experimental inicial:

-   objetivo aproximado: 500 tokens por chunk;
-   overlap aproximado: 75 tokens;
-   estos valores NO son definitivos;
-   deben poder configurarse para comparar posteriormente
    400/500/600/800 tokens.

El límite por tokens no debe destruir una unidad semántica coherente
solo para alcanzar exactamente el tamaño objetivo.

------------------------------------------------------------------------

## 6. Metadatos mínimos por chunk

Cada fragmento debería poder representarse aproximadamente así:

``` json
{
  "id": "chunk-000001",
  "document": "PlanEstonia.pdf",
  "page_start": 15,
  "page_end": 15,
  "section": "I. Diagnóstico del Distrito Metropolitano de Quito",
  "subsection": "Presupuesto Municipal y finanzas",
  "chunk_index": 1,
  "text": "...",
  "token_count": 487
}
```

Agregar metadatos adicionales únicamente si tienen utilidad real para
recuperación, filtrado, evaluación o presentación.

------------------------------------------------------------------------

## 7. FAQ

La aplicación tendrá una sección separada de preguntas frecuentes.

Las FAQ:

-   se agruparán por secciones temáticas reales del documento;
-   tendrán respuestas revisadas/precalculadas;
-   no deberán llamar al LLM en cada consulta;
-   incluirán referencias de página;
-   inicialmente pueden almacenarse como JSON estático versionado en
    Git.

Ejemplo:

``` json
{
  "id": "faq-001",
  "category": "movilidad",
  "question": "¿Qué propone el plan sobre transporte?",
  "answer": "...",
  "sources": [
    {
      "page": 32
    }
  ]
}
```

Las categorías definitivas se decidirán después de analizar la
estructura completa del PDF.

------------------------------------------------------------------------

## 8. Protección contra abuso

La aplicación será pública.

Diseñar desde el inicio pensando en:

-   Cloudflare Turnstile;
-   límite de longitud de pregunta;
-   validación de payload;
-   rate limiting;
-   límite de tokens de salida;
-   caché para preguntas repetidas o equivalentes cuando sea apropiado;
-   secretos únicamente en variables de entorno del backend;
-   ningún API key expuesto en Angular.

No implementar infraestructura compleja antes de validar el RAG.

------------------------------------------------------------------------

## 9. Estrategia de implementación

### Fase 1 --- Ingestión local

PRIMER OBJETIVO.

Construir un pipeline reproducible que:

1.  lea `PlanEstonia.pdf`;
2.  extraiga texto página por página;
3.  conserve el número físico de página;
4.  normalice texto sin alterar su significado;
5.  detecte encabezados cuando sea razonablemente posible;
6.  genere chunks;
7.  genere un archivo local de salida (JSON/JSONL);
8.  permita inspeccionar manualmente los chunks.

En esta fase NO implementar todavía:

-   Angular completo;
-   Cloudflare Pages;
-   Cloudflare Vectorize;
-   Gemini;
-   autenticación;
-   Turnstile;
-   diseño final.

Primero demostrar que el documento puede convertirse en chunks de buena
calidad.

### Fase 2 --- Evaluación del chunking

Crear pruebas con preguntas representativas y verificar:

-   si el fragmento correcto existe;
-   si conserva contexto suficiente;
-   si la página es correcta;
-   si tablas y cifras siguen siendo interpretables;
-   si una respuesta puede requerir múltiples chunks.

### Fase 3 --- Embeddings y retrieval

Después de validar la ingestión:

-   generar embeddings;
-   crear/configurar Vectorize;
-   indexar chunks;
-   implementar búsqueda semántica;
-   probar `topK`;
-   evaluar relevancia antes de integrar el LLM.

### Fase 4 --- Generación

Integrar Gemini mediante un provider desacoplado.

Entrada:

-   pregunta;
-   chunks recuperados;
-   metadatos.

Salida estructurada:

-   respuesta;
-   fuentes;
-   páginas;
-   opcionalmente score/metadata de diagnóstico solo en desarrollo.

### Fase 5 --- API y seguridad

Implementar Worker, validaciones, rate limiting, Turnstile, caché y
manejo seguro de secretos.

### Fase 6 --- Frontend

Construir Angular cuando el pipeline RAG ya sea confiable.

------------------------------------------------------------------------

## 10. Primera tarea para Codex

Antes de escribir código:

1.  inspeccionar la carpeta/repositorio;
2.  localizar `PlanEstonia.pdf`;
3.  leer este `CONTEXT.md`;
4.  proponer una estructura mínima del proyecto para la Fase 1;
5.  NO implementar todavía servicios cloud;
6.  NO generar el frontend completo;
7.  explicar qué librería propone para extracción del PDF y por qué;
8.  identificar riesgos del PDF: tablas, gráficos, encabezados, saltos
    de página, caracteres especiales;
9.  presentar el plan de archivos que pretende crear;
10. esperar aprobación antes de realizar una implementación amplia.

La primera implementación aprobada deberá limitarse al pipeline local de
ingestión y chunking.

------------------------------------------------------------------------

## 11. Entregable esperado de la primera implementación

El repositorio debería terminar inicialmente con una estructura
equivalente a:

``` text
project/
├── CONTEXT.md
├── README.md
├── documents/
│   └── PlanEstonia.pdf
├── scripts/
│   └── ingest.*
├── data/
│   └── chunks.jsonl
└── ...
```

Los nombres concretos pueden variar según el stack elegido.

El comando de ingestión debe ser reproducible.

Ejemplo conceptual:

``` bash
<command> documents/PlanEstonia.pdf
```

y producir:

``` text
data/chunks.jsonl
```

Al terminar debe mostrar un resumen semejante a:

``` text
Pages processed: ...
Chunks generated: ...
Average tokens/chunk: ...
Min tokens/chunk: ...
Max tokens/chunk: ...
Chunks without page metadata: 0
```

------------------------------------------------------------------------

## 12. Criterios de aceptación de la Fase 1

No considerar terminada la ingestión hasta comprobar:

-   [ ] El PDF completo puede procesarse sin error.
-   [ ] Todos los chunks tienen página de origen.
-   [ ] Ningún chunk está vacío.
-   [ ] No existen encabezados/pies repetitivos contaminando masivamente
    los chunks.
-   [ ] Las secciones no se mezclan arbitrariamente.
-   [ ] Las tablas importantes conservan información útil.
-   [ ] Se puede localizar el chunk correspondiente a una frase conocida
    del PDF.
-   [ ] El proceso es reproducible desde un clon limpio del repositorio.
-   [ ] No hay API keys ni secretos en Git.
-   [ ] El archivo generado puede inspeccionarse fácilmente.

------------------------------------------------------------------------

## 13. Reglas para Codex durante el proyecto

-   No asumir requisitos no indicados.
-   No cambiar arquitectura sin explicar primero la razón.
-   Preferir soluciones simples y mantenibles.
-   Evitar dependencias innecesarias.
-   Mantener proveedores externos desacoplados.
-   No exponer secretos.
-   Escribir código legible antes que abstracciones prematuras.
-   Documentar comandos necesarios para ejecutar localmente.
-   Ejecutar pruebas/lint cuando existan.
-   No modificar el PDF fuente.
-   No inventar contenido del Plan Estonia.
-   Las respuestas del RAG deben ser trazables al documento.

------------------------------------------------------------------------

## 14. Decisiones todavía abiertas

No tomar estas decisiones como definitivas sin evaluación:

-   tamaño óptimo de chunk;
-   overlap óptimo;
-   `topK`;
-   necesidad de búsqueda híbrida;
-   reranking;
-   modelo exacto de Gemini;
-   estrategia final de caché;
-   categorías definitivas de FAQ;
-   diseño visual definitivo.

Estas decisiones deben basarse en pruebas con el documento real.

------------------------------------------------------------------------

## 15. Prioridad inmediata

La prioridad NO es tener una aplicación visual funcionando rápidamente.

La prioridad es demostrar:

`PDF -> extracción correcta -> chunks trazables -> retrieval preciso -> respuesta fundamentada`

Solo después:

`API -> seguridad -> frontend -> despliegue`.
