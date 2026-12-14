"""Arma el sistema completo (lo usan la API y el worker): Redis, índice de Pinecone, RAG híbrido, checkpointer de
LangGraph en Redis y el grafo de agentes."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from langgraph.graph.state import CompiledStateGraph
from redis.asyncio import Redis

from app.config import Config, cargar_config
from app.graph import construir_grafo
from app.hitl import crear_enviador
from app.rag.corpus import cargar_corpus
from app.rag.indice import IndicePinecone
from app.rag.ingesta import asegurar_indice
from app.rag.recuperador import RecuperadorHibrido
from app.recursos import crear_embeddings, crear_modelo

log = logging.getLogger(__name__)


@dataclass
class Sistema:
    cfg: Config
    redis: Redis
    indice: IndicePinecone
    recuperador: RecuperadorHibrido
    grafo: CompiledStateGraph


@asynccontextmanager
async def iniciar_sistema() -> AsyncIterator[Sistema]:
    cfg = cargar_config()
    redis = Redis.from_url(cfg.redis_url, decode_responses=True)
    indice = IndicePinecone(cfg)
    try:
        await indice.abrir(crear_si_falta=cfg.ingestar_al_iniciar)
        embeddings = crear_embeddings(cfg)
        fragmentos = cargar_corpus(cfg.carpeta_conocimiento)
        if cfg.ingestar_al_iniciar:
            # primer arranque: si el índice está vacío se carga la base de conocimiento (docker compose up y listo)
            total = await asegurar_indice(cfg, indice, embeddings, fragmentos)
            log.info("Índice %s/%s listo con %d vectores", cfg.pinecone_index, cfg.pinecone_namespace, total)
        recuperador = RecuperadorHibrido(fragmentos, indice, embeddings)

        # el checkpointer de LangGraph también vive en Redis: las conversaciones sobreviven a un reinicio
        async with AsyncRedisSaver.from_conn_string(cfg.redis_url) as checkpointer:
            await checkpointer.asetup()
            grafo = construir_grafo(crear_modelo(cfg), checkpointer, crear_enviador(redis), recuperador)
            yield Sistema(cfg=cfg, redis=redis, indice=indice, recuperador=recuperador, grafo=grafo)
    finally:
        await indice.cerrar()
        await redis.aclose()
