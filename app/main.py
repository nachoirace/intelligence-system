"""API REST del sistema.

    POST /tasks                       → encola un pedido (nuevo o de una conversación existente) y devuelve el job_id
    GET  /tasks/{job_id}              → estado: PENDING / RUNNING / WAITING_APPROVAL / DONE / FAILED
    POST /tasks/{job_id}/approve      → decisión humana para las tareas críticas (app/hitl.py)
    GET  /conversations/{id}          → historial de la conversación (sale del checkpointer en Redis)
    GET  /health                      → Redis y el índice vectorial

Documentación interactiva en /docs.
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from langchain_core.messages import AIMessage, HumanMessage

from app import hitl, jobs
from app.observability import cerrar_observabilidad, iniciar_observabilidad
from app.schemas import Conversacion, EstadoTarea, Salud, TareaCreada, TareaRequest, Turno
from app.sistema import iniciar_sistema
from app.worker import iniciar_workers

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    iniciar_observabilidad()
    async with iniciar_sistema() as sistema:
        app.state.redis = sistema.redis
        app.state.grafo = sistema.grafo
        app.state.indice = sistema.indice
        workers = []
        if os.getenv("WORKERS_EN_API", "true").lower() == "true":
            workers = iniciar_workers(sistema.grafo, sistema.redis, int(os.getenv("WORKER_CONCURRENCY", "5")))
        yield
        for w in workers:
            w.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
    cerrar_observabilidad()


# FastAPI trae su propia telemetría HTTP: la apago para que en Phoenix haya una traza por ejecución del grafo y no
# una por cada GET /tasks/{id} del polling
app = FastAPI(
    title="Intelligence System",
    description="RAG híbrido + agentes con supervisor + API asíncrona + trazabilidad (Arize Phoenix).",
    version="1.0.0",
    lifespan=lifespan,
    telemetry={"tracing": False},
)
app.include_router(hitl.router)


@app.post("/tasks", status_code=202, response_model=TareaCreada)
async def crear_tarea(tarea: TareaRequest, request: Request) -> TareaCreada:
    """Encola el pedido y devuelve el job_id al instante: el grafo lo corre un worker en segundo plano."""
    try:
        job_id, conversation_id = await jobs.crear(
            request.app.state.redis, tarea.pedido, tarea.enviar_a, tarea.conversation_id
        )
    except jobs.ConversacionOcupada:
        raise HTTPException(status_code=409, detail="La conversación tiene un pedido en curso; esperá a que termine")
    return TareaCreada(job_id=job_id, conversation_id=conversation_id, status=jobs.Estado.PENDING,
                       estado_url=f"/tasks/{job_id}")


@app.get("/tasks/{job_id}", response_model=EstadoTarea, response_model_exclude_none=True)
async def estado_tarea(job_id: str, request: Request) -> EstadoTarea:
    job = await jobs.obtener(request.app.state.redis, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No existe ese job_id (o ya expiró)")
    return EstadoTarea.model_validate(job)


@app.get("/conversations/{conversation_id}", response_model=Conversacion)
async def conversacion(conversation_id: str, request: Request) -> Conversacion:
    """El historial sale del checkpointer de LangGraph (Redis): sigue estando después de reiniciar la API."""
    estado = await request.app.state.grafo.aget_state({"configurable": {"thread_id": conversation_id}})
    mensajes = estado.values.get("messages", []) if estado.values else []
    if not mensajes:
        raise HTTPException(status_code=404, detail="No existe esa conversación")
    turnos: list[Turno] = []
    for m in mensajes:
        if isinstance(m, HumanMessage) and not m.name:
            turnos.append(Turno(pedido=m.content))
        elif isinstance(m, AIMessage) and m.name == "sintesis" and turnos:
            turnos[-1].respuesta = m.content
        elif isinstance(m, AIMessage) and m.name == "aprobacion_humana" and turnos:
            turnos[-1].envio = m.content
    return Conversacion(conversation_id=conversation_id, turnos=turnos, esperando_aprobacion=bool(estado.next))


@app.get("/health", response_model=Salud)
async def health(request: Request) -> Salud:
    await request.app.state.redis.ping()
    return Salud(status="ok", redis="ok", vectores_en_indice=await request.app.state.indice.contar())
