# Evaluación de la entrega final

Antes de subir el repo lo probé desde cero: copié el proyecto, armé un entorno nuevo con Python 3.12, instalé
**sólo** lo de `requirements.txt` y corrí los tests (incluidos los de integración contra un Redis 8 real). Las 5
pruebas del sistema, la evaluación del RAG y la prueba de persistencia las corrí con la API real, OpenAI
(`gpt-4.1-mini`, `text-embedding-3-small`), Pinecone serverless y Arize Phoenix.

## Checklist de la consigna

| Punto | Estado | Dónde / evidencia |
|---|---|---|
| Sistema que resuelve una tarea compleja con RAG + agentes con supervisor + API + trazabilidad | ✅ | README; `pruebas/resultados.md` |
| Acceso a conocimiento específico (RAG) | ✅ | `app/rag/`: Pinecone + BM25 + RRF + filtros de metadata; `pruebas/evaluacion_rag.md` (Hit@4 100% con filtros) |
| Razonamiento multi-paso (agentes) | ✅ | `app/graph.py`: supervisor con rúbrica → investigador / analista → síntesis |
| Interfaz de API profesional y documentada | ✅ | `app/main.py` + `app/schemas.py`; OpenAPI en `/docs`; test `test_openapi_documenta_los_endpoints` |
| Trazabilidad completa | ✅ | Phoenix: nodos, LLM (tokens/costo), herramientas y spans RETRIEVER; `screenshots/`, `pruebas/trazas.md` |
| 1. Integración de código de los Módulos 6 y 7 en una estructura unificada | ✅ | `app/` (orquestador del M6 + API/Redis/HITL/Phoenix del M7 + RAG del M4) |
| 2. Comunicación con LLMs y bases de datos asíncrona | ✅ | `AsyncPinecone`, `ainvoke`, `aembed_*`, `redis.asyncio`, `AsyncRedisSaver`, `httpx` async |
| 3. Checkpointer para que las conversaciones no se pierdan al reiniciar | ✅ | `AsyncRedisSaver` (thread = conversación); reinicio real documentado en el README; test `test_la_conversacion_sobrevive_a_un_reinicio` |
| 4. Pydantic en entradas y salidas de la API y de las herramientas | ✅ | `response_model` en todos los endpoints; `args_schema` + `ResultadoBusqueda` / `ResultadoCalculo` / `ResultadoSentimiento` |
| 5. Al menos 5 pruebas con trazas visibles en Phoenix | ✅ | `scripts/pruebas_sistema.py` → 5 pruebas (6 turnos) en `DONE`; 8 trazas en Phoenix; capturas 01–05 |
| 6. README con diagrama de flujo del grafo de agentes | ✅ | README → "El grafo de agentes" (Mermaid) + arquitectura |
| 7. Despliegue local con una sola instrucción | ✅ | `docker compose up --build` o `./run.sh` (con ingesta automática del índice) |
| Errores a evitar: hard-coding | ✅ | modelos, índice, namespace y región desde el entorno (`app/config.py`); test `test_config_pide_las_variables_obligatorias` |
| Errores a evitar: llamadas sync dentro de `async def` | ✅ | sin `requests` ni clientes sync |
| Errores a evitar: falta de trazas | ✅ | cada ejecución deja su traza, con el RAG incluido |
| Python 3.12+ y todas las dependencias (incluido pytest) en `requirements.txt` | ✅ | |

## Tests (entorno limpio + Redis 8 real)

Versiones instaladas desde `requirements.txt`: fastapi 0.168.0, redis 8.2.0, langgraph 1.3.3,
langgraph-checkpoint-redis 0.7.0, langchain 1.6.0, langchain-openai 1.8.9, pinecone 11.0.0, rank-bm25 0.2.2,
arize-phoenix 23.0.0, arize-phoenix-otel 0.17.3, openinference-instrumentation-langchain 0.1.93, pytest 9.2.0,
pytest-asyncio 1.5.0, fakeredis 2.41.0, httpx 0.29.0.

```
$ pytest -v
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0
rootdir: intelligence-system
configfile: pytest.ini
testpaths: tests
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 53 items
tests/test_api.py::test_post_tasks_encola_y_devuelve_job_id_al_instante PASSED [  1%]
tests/test_api.py::test_post_tasks_valida_la_entrada[cuerpo0] PASSED     [  3%]
tests/test_api.py::test_post_tasks_valida_la_entrada[cuerpo1] PASSED     [  5%]
tests/test_api.py::test_post_tasks_valida_la_entrada[cuerpo2] PASSED     [  7%]
tests/test_api.py::test_post_tasks_valida_la_entrada[cuerpo3] PASSED     [  9%]
tests/test_api.py::test_un_pedido_a_la_vez_por_conversacion PASSED       [ 11%]
tests/test_api.py::test_get_task PASSED                                  [ 13%]
tests/test_api.py::test_approve_solo_si_esta_esperando PASSED            [ 15%]
tests/test_api.py::test_approve_valida_el_cuerpo PASSED                  [ 16%]
tests/test_api.py::test_historial_de_la_conversacion_sale_del_checkpointer PASSED [ 18%]
tests/test_api.py::test_health PASSED                                    [ 20%]
tests/test_api.py::test_openapi_documenta_los_endpoints PASSED           [ 22%]
tests/test_grafo.py::test_calcular_rechaza_lo_que_no_es_aritmetica[__import__('os').system('ls')] PASSED [ 24%]
tests/test_grafo.py::test_calcular_rechaza_lo_que_no_es_aritmetica[2 ** 1000] PASSED [ 26%]
tests/test_grafo.py::test_calcular_rechaza_lo_que_no_es_aritmetica[1 / 0] PASSED [ 28%]
tests/test_grafo.py::test_calcular_y_sentimiento_devuelven_salidas_validadas PASSED [ 30%]
tests/test_grafo.py::test_cada_agente_tiene_herramientas_acotadas PASSED [ 32%]
tests/test_grafo.py::test_estado PASSED                                  [ 33%]
tests/test_grafo.py::test_estructura_del_grafo PASSED                    [ 35%]
tests/test_grafo.py::test_que_tarea_es_critica PASSED                    [ 37%]
tests/test_grafo.py::test_delegacion_con_rag PASSED                      [ 39%]
tests/test_grafo.py::test_contexto_minimo_para_cada_especialista PASSED  [ 41%]
tests/test_grafo.py::test_el_supervisor_pide_refinar PASSED              [ 43%]
tests/test_grafo.py::test_limite_de_pasos PASSED                         [ 45%]
tests/test_grafo.py::test_segundo_turno_ve_la_conversacion_y_solo_sus_aportes PASSED [ 47%]
tests/test_grafo.py::test_numeros_inventados_por_el_analista_quedan_marcados PASSED [ 49%]
tests/test_integracion_redis.py::test_un_job_pausado_se_reanuda_desde_redis_con_otro_proceso PASSED [ 50%]
tests/test_integracion_redis.py::test_la_conversacion_sobrevive_a_un_reinicio PASSED [ 52%]
tests/test_rag.py::test_corpus_con_metadata_completa PASSED              [ 54%]
tests/test_rag.py::test_los_fragmentos_se_cortan_por_seccion PASSED      [ 56%]
tests/test_rag.py::test_documento_sin_metadata_falla PASSED              [ 58%]
tests/test_rag.py::test_tokenizar_saca_tildes_y_mayusculas PASSED        [ 60%]
tests/test_rag.py::test_ingesta_idempotente_y_solo_si_falta PASSED       [ 62%]
tests/test_rag.py::test_busqueda_lexica_encuentra_palabras_exactas PASSED [ 64%]
tests/test_rag.py::test_los_filtros_se_aplican_en_las_dos_busquedas PASSED [ 66%]
tests/test_rag.py::test_fusion_rrf PASSED                                [ 67%]
tests/test_rag.py::test_herramienta_del_investigador_valida_entrada_y_salida PASSED [ 69%]
tests/test_rag.py::test_sin_resultados PASSED                            [ 71%]
tests/test_rag.py::test_config_pide_las_variables_obligatorias PASSED    [ 73%]
tests/test_rag.py::test_numeros_entiende_los_formatos PASSED             [ 75%]
tests/test_rag.py::test_detecta_numeros_inventados PASSED                [ 77%]
tests/test_rag.py::test_resultados_de_calculos PASSED                    [ 79%]
tests/test_worker.py::test_job_normal_termina_en_done PASSED             [ 81%]
tests/test_worker.py::test_si_el_agente_falla_el_job_queda_en_failed PASSED [ 83%]
tests/test_worker.py::test_un_error_en_medio_del_grafo_tambien_es_failed PASSED [ 84%]
tests/test_worker.py::test_tarea_critica_pausa_hasta_la_aprobacion_y_despues_envia PASSED [ 86%]
tests/test_worker.py::test_tarea_critica_rechazada_no_envia_nada PASSED  [ 88%]
tests/test_worker.py::test_varios_workers_procesan_jobs_en_paralelo PASSED [ 90%]
tests/test_worker.py::test_cada_job_deja_una_traza_con_su_id PASSED      [ 92%]
tests/test_worker.py::test_el_worker_sobrevive_a_un_corte_de_redis PASSED [ 94%]
tests/test_worker.py::test_cerrar_observabilidad_vacia_el_buffer PASSED  [ 96%]
tests/test_worker.py::test_la_conversacion_sigue_tomada_mientras_espera_aprobacion PASSED [ 98%]
tests/test_worker.py::test_dos_turnos_de_la_misma_conversacion PASSED    [100%]
============================== 53 passed in 5.96s ==============================
```

## Corridas reales

| Qué | Resultado | Evidencia |
|---|---|---|
| 5 pruebas del sistema (concurrentes) | 6 turnos en `DONE`; números verificados contra los documentos | `pruebas/resultados.md` |
| Evaluación del RAG (12 preguntas) | vectorial 92% · BM25 100% · híbrida 92% · **híbrida + filtros 100% (MRR 1,00)** | `pruebas/evaluacion_rag.md` |
| Persistencia | Reinicio de la API → `GET /conversations/{id}` con 2 turnos → tercer turno que usa el contexto | README → "Persistencia" |
| Phoenix | 8 trazas · 111.266 tokens · US$ 0,059 · p50 22,7 s · p95 45,6 s | `pruebas/trazas.md`, `screenshots/` |
