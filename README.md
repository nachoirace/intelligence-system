# Intelligence System

Sistema de IA de punta a punta para responder preguntas de negocio sobre una empresa (los auriculares **Aura X**)
que requieren **buscar conocimiento**, **razonar en varios pasos** y **calcular**:

- **RAG híbrido** sobre la base de conocimiento de la empresa: Pinecone + BM25, fusionados con RRF, con filtros de
  metadata.
- **Agentes con supervisor** (LangGraph):
  - un investigador que usa el RAG;
  - un analista que calcula y analiza el sentimiento de las reseñas;
  - un supervisor que delega y controla la calidad con una rúbrica;
  - una síntesis final;
  - un paso de aprobación humana para las acciones críticas.
- **API profesional y asíncrona** (FastAPI): encola los pedidos, los workers los procesan en segundo plano, hay
  conversaciones de varios turnos y documentación OpenAPI en `/docs`.
- **Persistencia:** el estado de los jobs y el checkpointer de LangGraph viven en **Redis**, así que las
  conversaciones sobreviven a un reinicio.
- **Trazabilidad completa** en **Arize Phoenix**: cada nodo, cada llamada al LLM (tokens y costo), cada herramienta y
  cada búsqueda RAG, con los documentos recuperados.

```bash
curl -X POST localhost:8000/tasks -H 'content-type: application/json' \
  -d '{"pedido": "¿Cuánto crecieron las ventas de Aura X de 2024 a 2025, en unidades y en facturación?"}'
# → {"job_id": "…", "conversation_id": "…", "status": "PENDING"}   (responde en milisegundos)

curl localhost:8000/tasks/<job_id>
```
```
- Unidades vendidas: aumentaron en 900 unidades, pasando de 6.200 en 2024 a 7.100 en 2025, lo que representa un
  crecimiento del 14,52% [VENT-2024, VENT-2025].
- Facturación: creció en 59.100.000 pesos, de 260.400.000 pesos en 2024 a 319.500.000 pesos en 2025, un aumento
  del 22,70% [VENT-2024, VENT-2025].
```

## Qué integra de cada módulo

| Hito del programa | Dónde está |
|---|---|
| Cimientos asíncronos | Todo es `async`: FastAPI, `redis.asyncio`, `AsyncPinecone`, `ChatOpenAI.ainvoke`, `OpenAIEmbeddings.aembed_*`. Ninguna llamada sync adentro de un `async def`. |
| RAG avanzado | `app/rag/`: búsqueda vectorial (Pinecone) + léxica (BM25), fusión RRF, filtros de metadata (tipo, año), fragmentos con título de contexto, ingesta idempotente y evaluación con golden set. |
| Inteligencia colectiva | `app/graph.py`: supervisor con rúbrica + investigador + analista + síntesis, con contexto mínimo por especialista y límite de pasos. |
| Robustez y despliegue | `app/main.py`, `app/worker.py`, `app/hitl.py`: API asíncrona, workers, Redis, checkpointer, aprobación humana, Phoenix y Docker Compose. |

## Arquitectura

```mermaid
flowchart LR
    C[Cliente] -- "POST /tasks · GET /tasks/{id}<br/>POST /tasks/{id}/approve<br/>GET /conversations/{id}" --> API[FastAPI]
    API -- "job:{id} · cola:tareas" --> R[(Redis 8)]
    R -- BLPOP --> W[Workers asyncio]
    W --> G[Grafo de agentes<br/>LangGraph]
    G -- checkpoints por conversación --> R
    G -- "buscar_conocimiento" --> RAG[RAG híbrido<br/>BM25 + RRF]
    RAG -- búsqueda vectorial --> P[(Pinecone)]
    G -- LLM y embeddings --> O[OpenAI]
    W -- trazas OTLP --> PH[Arize Phoenix]
```

## El grafo de agentes

```mermaid
flowchart TD
    START([START]) --> S[supervisor<br/><i>decide quién trabaja · rúbrica de calidad</i>]
    S -. investigador .-> I[investigador<br/><i>buscar_conocimiento · RAG</i>]
    S -. analista .-> A[analista<br/><i>calcular · analizar_sentimiento</i>]
    I --> S
    A --> S
    S -. FINALIZAR .-> SI[sintesis<br/><i>respuesta final con citas</i>]
    SI -. "tarea crítica<br/>(enviar_a)" .-> H[aprobacion_humana<br/><i>interrupt · espera POST /approve</i>]
    SI -. no crítica .-> END([END])
    H --> END
```

Es el mismo grafo que devuelve `construir_grafo(...).get_graph()`. Las flechas punteadas son aristas condicionales.

- **supervisor:** recibe el pedido, la conversación anterior y los aportes del turno, y decide con salida
  estructurada (`Literal["investigador", "analista", "FINALIZAR"]`) quién trabaja y con qué instrucción. Sólo
  finaliza si se cumple su rúbrica:
  1. cada dato tiene su documento de origen;
  2. todo número derivado lo calculó el analista;
  3. el analista no tiene advertencias de números sin origen (ver abajo);
  4. las reseñas se procesaron con `analizar_sentimiento`.
- **investigador** (`create_agent` + `buscar_conocimiento`): busca en el RAG, con filtros de tipo y año cuando el
  pedido los menciona. No calcula.
- **analista** (`create_agent` + `calcular` + `analizar_sentimiento`): procesa sólo los datos que trajo el
  investigador. `calcular` evalúa aritmética con `ast` (sin `eval`) y devuelve el número ya formateado.
- **Contexto mínimo:** los especialistas no ven la conversación. Reciben sólo la instrucción del supervisor, y el
  analista además recibe los datos del investigador de este turno.
- **Validación determinística** (`app/validacion.py`): después de cada intervención del analista, el código revisa
  que cada número usado en `calcular` salga de los datos del investigador, de la instrucción o de un cálculo
  anterior. Si aparece un número inventado (por ejemplo, un precio que no está en ningún documento), el aporte queda
  marcado y el supervisor lo manda a corregir. Lo agregué porque en las pruebas el modelo llegó a inventar un precio
  y con el prompt solo no alcanzaba.
- **Límite de pasos:** como máximo 6 decisiones del supervisor por pedido, más el `recursion_limit` de LangGraph.

## RAG híbrido

**Base de conocimiento:** `data/conocimiento/` tiene 11 documentos en Markdown (ventas 2024 y 2025, reseñas,
devoluciones, marketing, competencia, ficha técnica y política de garantía). Cada uno arranca con su metadata
(`id`, `titulo`, `tipo`, `anio`, `area`, `fecha`).

```
documentos .md ──► fragmentos por sección (21) ──► embeddings (OpenAI) ──► Pinecone (con metadata)
                   cada fragmento lleva adelante                          │
                   "título del documento — sección"                       │
consulta ──► vectorial (Pinecone, top 10, filtro) ──┐                     │
        └──► léxica (BM25, top 10, filtro) ─────────┴─► RRF (0,7 / 0,3) ──► top k fragmentos
```

- **Vectorial:** entiende paráfrasis ("opiniones" ≈ "reseñas"). **Léxica:** es mejor con números y nombres exactos
  ("Q3", "Nimbus Pro"). La **fusión RRF** suma `peso / (60 + posición)` de cada lista.
- **Filtros de metadata:** `tipo` y `anio` se aplican en las dos búsquedas. En Pinecone van como `filter`.
- **Ingesta idempotente:** cada fragmento tiene un id fijo (`VENT-2025-c1`). En el primer arranque, si el namespace
  está vacío, la API crea el índice serverless y sube la base sola (`INGESTAR_AL_INICIAR`). También se puede correr
  a mano con `python -m app.rag.ingesta`.
- **Trazabilidad:** cada búsqueda es un span `RETRIEVER` en Phoenix, con los documentos, su puntaje y qué búsqueda
  los encontró (ver la captura 02).

**Evaluación** (`python -m scripts.evaluar_rag`, 12 preguntas del golden set `data/golden_set.json`, resultados en
[`pruebas/evaluacion_rag.md`](pruebas/evaluacion_rag.md)):

| Búsqueda | Hit@4 | MRR |
|---|---|---|
| vectorial | 92% | 0,88 |
| léxica (BM25) | 100% | 0,96 |
| híbrida (RRF) | 92% | 0,92 |
| **híbrida + filtros de metadata** | **100%** | **1,00** |

Con una base tan chica, BM25 sola anda muy bien. La pregunta que falla sin filtros es "¿Qué opinaban los clientes en
2024?": la búsqueda vectorial no la ubica entre los 10 primeros y RRF no la salva. Probé otros pesos (de 0,3 a 0,7)
y ninguno mejoraba el resultado. Con los filtros de metadata, que es como la usa el investigador, la recuperación es perfecta.

## Estructura

```
├── app/
│   ├── main.py            # FastAPI: endpoints (todos con modelos Pydantic de entrada y salida)
│   ├── schemas.py         # los modelos Pydantic de la API
│   ├── sistema.py         # arma todo: Redis, Pinecone, RAG, checkpointer y grafo
│   ├── graph.py           # grafo de agentes: supervisor, especialistas, síntesis, conversación
│   ├── agents/            # investigador (RAG) y analista (calcular, sentimiento), salidas validadas con Pydantic
│   ├── rag/               # corpus, índice Pinecone async, recuperador híbrido, ingesta
│   ├── validacion.py      # chequeo determinístico de los números del analista
│   ├── worker.py          # consume la cola, corre o reanuda el grafo, PENDING/RUNNING/…/DONE/FAILED
│   ├── jobs.py            # estado de los jobs en Redis (y un job a la vez por conversación)
│   ├── hitl.py            # tarea crítica, nodo con interrupt() y POST /tasks/{id}/approve
│   ├── observability.py   # Phoenix (OpenInference) y decoradores de trazas
│   ├── config.py          # configuración desde variables de entorno
│   ├── recursos.py        # LLM y embeddings
│   └── state.py           # estado del grafo
├── data/
│   ├── conocimiento/      # la base de conocimiento (11 documentos con metadata)
│   └── golden_set.json    # preguntas para evaluar el RAG
├── scripts/
│   ├── pruebas_sistema.py # las 5 pruebas del sistema contra la API
│   ├── evaluar_rag.py     # Hit@4 y MRR del RAG
│   └── exportar_trazas.py # resumen de las trazas de Phoenix en texto
├── pruebas/               # resultados de las pruebas, de la evaluación y de las trazas
├── screenshots/           # capturas de Phoenix
├── tests/                 # 53 tests (sin red ni API keys, más integración con Redis real)
├── docker-compose.yml     # Redis 8 + Phoenix + API
├── run.sh                 # una sola instrucción
├── Dockerfile
├── evaluacion.md          # checklist de la consigna
├── .env.example
└── requirements.txt
```

## Cómo levantarlo (una sola instrucción)

Requiere **Docker** y keys de **OpenAI** y **Pinecone** (el plan gratuito de Pinecone alcanza).

```bash
cp .env.example .env        # completá OPENAI_API_KEY y PINECONE_API_KEY
docker compose up --build   # o ./run.sh, que además espera a que la API esté lista
```

- **API:** <http://localhost:8000/docs>
- **Phoenix:** <http://localhost:6006>

En el primer arranque la API crea el índice `PINECONE_INDEX_NAME` (si no existe) y carga la base de conocimiento.

**Sin Docker para la API** (por ejemplo, para desarrollar):

```bash
docker compose up -d redis phoenix      # Redis 8 y Phoenix
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt         # incluye pytest
uvicorn app.main:app --port 8000
```

| Variable | Ejemplo | Descripción |
|---|---|---|
| `OPENAI_API_KEY` | – | Obligatoria |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Modelo de los agentes (obligatoria) |
| `EMBEDDING_MODEL` / `EMBEDDING_DIMENSION` | `text-embedding-3-small` / `1536` | Embeddings (obligatorias; la dimensión tiene que coincidir con el índice) |
| `PINECONE_API_KEY` | – | Obligatoria |
| `PINECONE_INDEX_NAME` / `PINECONE_NAMESPACE` | `intelligence-system` / `aura-x` | Índice y namespace (obligatorias) |
| `PINECONE_CLOUD` / `PINECONE_REGION` | `aws` / `us-east-1` | Dónde se crea el índice serverless |
| `INGESTAR_AL_INICIAR` | `true` | Cargar la base si el namespace está vacío |
| `REDIS_URL` | `redis://localhost:6379` | Redis 8 o Redis Stack |
| `WORKERS_EN_API` / `WORKER_CONCURRENCY` | `true` / `5` | Workers dentro de la API y cuántos jobs en paralelo |
| `PHOENIX_ENABLED` / `PHOENIX_COLLECTOR_ENDPOINT` / `PHOENIX_PROJECT_NAME` | `true` / `http://localhost:6006` / `intelligence-system` | Trazas |

No hay modelos, índices ni namespaces escritos en el código: si falta una variable obligatoria, el sistema no
arranca y dice cuál falta.

## La API

| Método | Ruta | Qué hace |
|---|---|---|
| `POST` | `/tasks` | Encola un pedido y devuelve `job_id` y `conversation_id` al instante (202). Con `conversation_id` sigue una conversación; con `enviar_a` la tarea es crítica. |
| `GET` | `/tasks/{job_id}` | Estado del job: `PENDING`, `RUNNING`, `WAITING_APPROVAL`, `DONE` o `FAILED`, con el resultado, los agentes y herramientas usados, el borrador para aprobar o el error. |
| `POST` | `/tasks/{job_id}/approve` | Decisión humana `{"aprobado": true/false, "comentario": "…"}` (sólo si está en `WAITING_APPROVAL`; si no, 409). |
| `GET` | `/conversations/{id}` | Historial de la conversación, leído del checkpointer en Redis. |
| `GET` | `/health` | Redis y cantidad de vectores en el índice. |

**Conversación de varios turnos:**

```bash
curl -X POST localhost:8000/tasks -H 'content-type: application/json' \
  -d '{"pedido": "¿Cuántas devoluciones hubo en 2025, por qué motivos y cuánto le costaron a la empresa los reemplazos?"}'
# → conversation_id: 72dc1573-…

curl -X POST localhost:8000/tasks -H 'content-type: application/json' \
  -d '{"pedido": "¿Y cómo se compara con 2024?", "conversation_id": "72dc1573-…"}'
```

Mientras un pedido de la conversación está en curso, otro pedido a la misma conversación devuelve 409: dos turnos a
la vez pisarían el mismo checkpoint.

**Tarea crítica (human-in-the-loop):** si el pedido trae `enviar_a`, después de la síntesis el grafo llama a
`interrupt()` y el job pasa a `WAITING_APPROVAL` con el borrador. Con `POST /tasks/{id}/approve` el worker reanuda el
grafo con `Command(resume=decision)`. Si se aprueba, recién ahí se envía el informe (en este prototipo, a la lista
`informes_enviados` de Redis); si se rechaza, no se manda nada.

**Errores:** si el grafo falla en segundo plano, el job queda en `FAILED` con el error y la conversación se libera.
El cliente nunca se queda esperando para siempre.

## Persistencia: las conversaciones sobreviven a un reinicio

El checkpointer de LangGraph es `AsyncRedisSaver`, y el `thread_id` es el `conversation_id`. Prueba real: después de
la conversación de dos turnos de arriba, **reinicié la API** y:

```bash
curl localhost:8000/conversations/72dc1573-…
# → 2 turnos, con sus pedidos y respuestas (salen de Redis)

curl -X POST localhost:8000/tasks -H 'content-type: application/json' \
  -d '{"pedido": "De esos dos años, ¿en cuál fue mayor el costo total de los reemplazos y por cuánto?", "conversation_id": "72dc1573-…"}'
```
```
El costo total de los reemplazos de Auriculares Aura X fue mayor en 2025 que en 2024:
- En 2024: 4.158.000 pesos (198 devoluciones × 21.000 pesos) [DEV-2024, POL-GARANTIA].
- En 2025: 5.964.000 pesos (284 devoluciones × 21.000 pesos) [DEV-2025, POL-GARANTIA].
La diferencia de costo entre ambos años fue de 1.806.000 pesos, siendo mayor en 2025 [DEV-2024, DEV-2025, POL-GARANTIA].
```

El tercer turno entendió "esos dos años" gracias a la conversación guardada en Redis.

## Validación con Pydantic

- **API:** `TareaRequest`, `DecisionHumana` (entrada) y `TareaCreada`, `EstadoTarea`, `AprobacionAceptada`,
  `Conversacion`, `Salud` (salida, como `response_model` de cada endpoint). Por ejemplo, un pedido de menos de 5
  caracteres, un mail inválido o un `conversation_id` con caracteres raros devuelven 422.
- **Herramientas de los agentes:**
  - Entradas: `args_schema` en las tres; `tipo` es un `Literal` y `k` va de 1 a 8.
  - Salidas: `ResultadoBusqueda`, `ResultadoCalculo`, `ResultadoSentimiento`.
- **Supervisor:** `DecisionSupervisor` con `with_structured_output`.
- **Corpus:** cada fragmento es un `Fragmento`, y un documento sin metadata no se carga.

## Observabilidad y las 5 pruebas del sistema

```bash
python -m scripts.pruebas_sistema     # 5 pruebas contra la API → pruebas/resultados.md
python -m scripts.exportar_trazas     # resumen de las trazas de Phoenix → pruebas/trazas.md
```

Las pruebas se mandan juntas (concurrentes), salvo el segundo turno de la conversación, que va después del primero.
Resultados reales con `gpt-4.1-mini`, todos en `DONE`. El detalle con las respuestas y las herramientas usadas está
en [`pruebas/resultados.md`](pruebas/resultados.md).

| Prueba | Qué ejercita | Resultado |
|---|---|---|
| 1. RAG + cálculo | 4 búsquedas con filtros (ventas 2024 y 2025) + 6 cálculos | Unidades +900 (+14,52%), facturación +59.100.000 (+22,70%) |
| 2. RAG + sentimiento | Reseñas de los dos años + `analizar_sentimiento` | Empeoró: 75% → 50% positivas, puntaje 0,5 → 0,12 |
| 3. Conversación (2 turnos) | Memoria del checkpointer: "¿Y cómo se compara con 2024?" | +86 devoluciones (+43,43%), costo de reemplazos 4.158.000 → 5.964.000 |
| 4. Tarea crítica | `WAITING_APPROVAL` → aprobación → `enviar_informe` | Resumen de marketing 2025 y del Q4 enviado a gerencia |
| 5. Fuera de la base | Ventas de 2023 (no existen) | Busca con y sin filtros y responde que no hay datos, sin estimar |

Phoenix tiene 8 trazas, incluyendo el tercer turno después del reinicio: 111.266 tokens, **US$ 0,059 en total**,
latencia p50 22,7 s y p95 45,6 s ([`pruebas/trazas.md`](pruebas/trazas.md)).

**Qué se traza:**
- La instrumentación OpenInference de LangChain/LangGraph genera un span por nodo, por llamada al LLM (con modelo y
  tokens, de donde Phoenix saca el costo) y por herramienta.
- `@tracer.chain` en `Worker.procesar` (el span raíz de cada job, con `job.id`) y `@tracer.tool` en
  `enviar_informe`.
- Un span `RETRIEVER` por búsqueda RAG, con los documentos.
- `session_id = conversation_id`: todos los turnos de una conversación, y la pausa con su reanudación, quedan en la
  misma sesión de Phoenix.

Además, apagué la telemetría HTTP propia de FastAPI para que el polling de `GET /tasks` no llene Phoenix de trazas, y
al apagar la API se vacía el buffer de spans.

| | |
|---|---|
| Las trazas de las pruebas, con latencia, tokens y costo | ![](screenshots/01_trazas.png) |
| Una búsqueda RAG por dentro: span `retriever` con consulta, filtros y documentos (puntaje, metadata y qué búsqueda los encontró) | ![](screenshots/02_rag_documentos_recuperados.png) |
| La conversación de dos turnos agrupada en una sesión | ![](screenshots/03_conversacion_dos_turnos.png) |
| La reanudación aprobada: `aprobacion_humana` → `enviar_informe` | ![](screenshots/04_hitl_aprobacion_enviar_informe.png) |
| Métricas de la tanda: 7 trazas ok, latencia por percentiles y costo | ![](screenshots/05_metricas_latencia_costo.png) |

## Errores comunes que evité

- **Hard-coding:** los modelos, el índice, el namespace y la región salen de variables de entorno (`app/config.py`).
- **Sincronicidad:** no hay `requests` ni clientes sync adentro de funciones `async`. Pinecone usa `AsyncPinecone`,
  OpenAI se llama con `ainvoke`/`aembed_*` y Redis con `redis.asyncio`. Los scripts usan `httpx` async.
- **Falta de trazas:** cada ejecución deja su traza completa en Phoenix, con el RAG incluido.

## Tests

```bash
pytest                 # 53 tests, sin red ni API keys
pytest -m integracion  # sólo los que necesitan un Redis 8 real (docker compose up -d redis)
```

Para los tests sin red uso un Redis falso, un índice vectorial en memoria con la misma interfaz que el de Pinecone,
embeddings falsos sobre los documentos reales y un modelo que sigue un guion. Los 2 tests de integración se saltean
si no hay un Redis 8 en `REDIS_URL`.

Cubren:
- el RAG: corpus y metadata, ingesta idempotente, BM25, filtros, la fórmula de RRF y la herramienta con su validación;
- la validación determinística de números;
- el grafo: delegación, contexto mínimo, refinamiento, límite de pasos, conversación de dos turnos y números
  inventados marcados;
- la API: 202 inmediato, validación 422, 409 por conversación ocupada, historial y OpenAPI;
- el worker: `DONE`, `FAILED`, pausa y reanudación, workers en paralelo y que sobrevive a un corte de Redis;
- las trazas;
- con Redis real: un job pausado que se reanuda desde otro proceso, y una conversación que sigue después de
  "reiniciar".
