"""Integración con un Redis de verdad (Redis 8 o Redis Stack, por los módulos JSON y Search que usa el
AsyncRedisSaver). Si no hay uno en REDIS_URL, se saltean.

    docker compose up -d redis && pytest -m integracion
"""

import json
import os
import uuid

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from redis.asyncio import Redis

from app import jobs
from app.graph import construir_grafo
from app.hitl import BANDEJA_DE_SALIDA, crear_enviador
from app.worker import Worker
from tests.conftest import decision, guion, guion_completo

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
pytestmark = pytest.mark.integracion


@pytest.fixture
async def redis_real():
    cliente = Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        modulos = {m["name"] for m in await cliente.module_list()}
    except Exception:
        await cliente.aclose()
        pytest.skip(f"No hay Redis en {REDIS_URL}")
    if not {"ReJSON", "search"} <= modulos:
        await cliente.aclose()
        pytest.skip("El Redis no tiene los módulos JSON y Search (usá Redis 8 o Redis Stack)")
    yield cliente
    await cliente.aclose()


async def procesar_nuevo(grafo, redis, pedido, enviar_a=None, conversation_id=None):
    job_id, conv = await jobs.crear(redis, pedido, enviar_a, conversation_id)
    await redis.lrem(jobs.COLA, 0, json.dumps({"job_id": job_id, "accion": "ejecutar"}))
    return job_id, conv, await Worker(grafo, redis).procesar({"job_id": job_id, "accion": "ejecutar"})


async def test_un_job_pausado_se_reanuda_desde_redis_con_otro_proceso(redis_real, recuperador):
    """Corre hasta la pausa con un checkpointer, lo cierra (como si se cayera la API) y reanuda con otro."""
    enviar = crear_enviador(redis_real)
    await redis_real.delete(BANDEJA_DE_SALIDA)

    async with AsyncRedisSaver.from_conn_string(REDIS_URL) as checkpointer:
        await checkpointer.asetup()
        job_id, conv, estado = await procesar_nuevo(
            construir_grafo(guion_completo(), checkpointer, enviar, recuperador), redis_real,
            "¿Cuánto crecieron las ventas?", "gerencia@empresa.com")
        assert estado == "WAITING_APPROVAL"

    # "otro proceso": checkpointer y grafo nuevos; el estado del grafo sale de Redis
    async with AsyncRedisSaver.from_conn_string(REDIS_URL) as checkpointer:
        grafo = construir_grafo(guion_completo(), checkpointer, enviar, recuperador)
        guardado = await grafo.aget_state({"configurable": {"thread_id": conv}})
        assert guardado.next == ("aprobacion_humana",)
        assert await jobs.pasar_a_reanudar(redis_real, job_id)
        estado = await Worker(grafo, redis_real).procesar(
            {"job_id": job_id, "accion": "reanudar", "decision": {"aprobado": True}})

    job = await jobs.obtener(redis_real, job_id)
    assert estado == job["status"] == "DONE" and job["envio"]["estado"] == "enviado"
    assert await redis_real.llen(BANDEJA_DE_SALIDA) == 1
    await redis_real.delete(jobs.PREFIJO + job_id, BANDEJA_DE_SALIDA)


async def test_la_conversacion_sobrevive_a_un_reinicio(redis_real, recuperador):
    """Turno 1 con un checkpointer; "reinicio"; turno 2 con otro: el supervisor ve el turno 1."""
    enviar = crear_enviador(redis_real)
    conversacion = f"test-{uuid.uuid4()}"
    async with AsyncRedisSaver.from_conn_string(REDIS_URL) as checkpointer:
        await checkpointer.asetup()
        _, _, estado = await procesar_nuevo(construir_grafo(guion_completo(), checkpointer, enviar, recuperador),
                                            redis_real, "¿Cuánto crecieron las ventas?", conversation_id=conversacion)
        assert estado == "DONE"

    segundo = guion([decision("FINALIZAR")], [AIMessage("Eso fue entre 2024 y 2025 [VENT-2024] [VENT-2025].")])
    async with AsyncRedisSaver.from_conn_string(REDIS_URL) as checkpointer:
        job_id, _, estado = await procesar_nuevo(construir_grafo(segundo, checkpointer, enviar, recuperador),
                                                 redis_real, "¿Entre qué años era eso?", conversation_id=conversacion)
    assert estado == "DONE"
    consulta = "".join(str(m.content) for m in segundo.recibido_por_supervisor[0])
    assert "Conversación anterior" in consulta and "14,52%" in consulta
    await redis_real.delete(jobs.PREFIJO + job_id)
