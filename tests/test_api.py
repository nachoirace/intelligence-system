"""Endpoints de la API con Redis falso. No se levanta el lifespan: los endpoints sólo tocan Redis (o leen el
checkpointer) y devuelven al instante, sin correr el grafo."""

import json
import time

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app import jobs
from app.graph import config_de_conversacion, construir_grafo, entrada_del_turno
from app.main import app
from app.schemas import EstadoTarea, TareaCreada
from tests.conftest import IndiceEnMemoria, guion_completo


@pytest.fixture
async def cliente(redis, recuperador):
    app.state.redis = redis
    app.state.indice = IndiceEnMemoria()
    app.state.grafo = construir_grafo(guion_completo(), InMemorySaver(), lambda d, i: None, recuperador)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_post_tasks_encola_y_devuelve_job_id_al_instante(cliente, redis):
    inicio = time.perf_counter()
    r = await cliente.post("/tasks", json={"pedido": "¿Cuánto crecieron las ventas?"})
    assert time.perf_counter() - inicio < 0.5  # no espera al grafo
    assert r.status_code == 202
    cuerpo = TareaCreada.model_validate(r.json())  # la respuesta cumple el esquema
    assert cuerpo.status == "PENDING" and cuerpo.estado_url == f"/tasks/{cuerpo.job_id}"
    assert json.loads(await redis.lindex(jobs.COLA, 0)) == {"job_id": cuerpo.job_id, "accion": "ejecutar"}
    assert await redis.ttl(jobs.PREFIJO + cuerpo.job_id) > 0


@pytest.mark.parametrize("cuerpo", [
    {"pedido": "hola"},
    {"pedido": "Un pedido válido", "enviar_a": "no-es-un-mail"},
    {"pedido": "Un pedido válido", "conversation_id": "con espacios y / barras"},
    {},
])
async def test_post_tasks_valida_la_entrada(cliente, cuerpo):
    assert (await cliente.post("/tasks", json=cuerpo)).status_code == 422


async def test_un_pedido_a_la_vez_por_conversacion(cliente, redis):
    primero = (await cliente.post("/tasks", json={"pedido": "Primer pedido largo"})).json()
    r = await cliente.post("/tasks", json={"pedido": "Seguimiento", "conversation_id": primero["conversation_id"]})
    assert r.status_code == 409
    # cuando el primero termina, la conversación se libera
    await jobs.liberar_conversacion(redis, primero["conversation_id"], primero["job_id"])
    r = await cliente.post("/tasks", json={"pedido": "Seguimiento", "conversation_id": primero["conversation_id"]})
    assert r.status_code == 202 and r.json()["conversation_id"] == primero["conversation_id"]


async def test_get_task(cliente):
    creada = (await cliente.post("/tasks", json={"pedido": "Reseñas de clientes", "enviar_a": "a@b.com"})).json()
    r = await cliente.get(f"/tasks/{creada['job_id']}")
    estado = EstadoTarea.model_validate(r.json())
    assert estado.status == "PENDING" and estado.enviar_a == "a@b.com"
    assert estado.conversation_id == creada["conversation_id"]
    assert "resultado" not in r.json()  # los campos vacíos no se mandan
    assert (await cliente.get("/tasks/no-existe")).status_code == 404


async def test_approve_solo_si_esta_esperando(cliente, redis):
    job_id = (await cliente.post("/tasks", json={"pedido": "Mandá el informe", "enviar_a": "a@b.com"})).json()["job_id"]
    assert (await cliente.post(f"/tasks/{job_id}/approve", json={"aprobado": True})).status_code == 409
    assert (await cliente.post("/tasks/no-existe/approve", json={"aprobado": True})).status_code == 404

    await jobs.actualizar(redis, job_id, jobs.Estado.WAITING_APPROVAL,
                          aprobacion_pendiente={"accion": "enviar_informe", "destinatario": "a@b.com", "motivo": "m", "borrador": "x"})
    r = await cliente.post(f"/tasks/{job_id}/approve", json={"aprobado": True, "comentario": "ok"})
    assert r.status_code == 202 and r.json() == {"job_id": job_id, "status": "PENDING",
                                                 "decision": {"aprobado": True, "comentario": "ok"}}
    assert json.loads(await redis.lindex(jobs.COLA, -1))["accion"] == "reanudar"
    assert (await cliente.post(f"/tasks/{job_id}/approve", json={"aprobado": False})).status_code == 409


async def test_approve_valida_el_cuerpo(cliente):
    assert (await cliente.post("/tasks/x/approve", json={"comentario": "falta aprobado"})).status_code == 422


async def test_historial_de_la_conversacion_sale_del_checkpointer(cliente):
    grafo = app.state.grafo
    await grafo.ainvoke(entrada_del_turno("¿Cuánto crecieron las ventas?"), config_de_conversacion("conv-1", "j1"))
    r = await cliente.get("/conversations/conv-1")
    assert r.status_code == 200
    assert r.json()["turnos"] == [{"pedido": "¿Cuánto crecieron las ventas?",
                                   "respuesta": "Las ventas crecieron un 14,52%: de 6.200 a 7.100 unidades [VENT-2024] [VENT-2025].",
                                   "envio": None}]
    assert r.json()["esperando_aprobacion"] is False
    assert (await cliente.get("/conversations/no-existe")).status_code == 404


async def test_health(cliente):
    assert (await cliente.get("/health")).json() == {"status": "ok", "redis": "ok", "vectores_en_indice": 0}


async def test_openapi_documenta_los_endpoints(cliente):
    rutas = (await cliente.get("/openapi.json")).json()["paths"]
    assert {"/tasks", "/tasks/{job_id}", "/tasks/{job_id}/approve", "/conversations/{conversation_id}", "/health"} <= set(rutas)
