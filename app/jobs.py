"""Estado de los jobs en Redis.

- job:<id>                   hash con el estado del job
- cola:tareas                lista que hace de cola (RPUSH / BLPOP)
- conversacion:<id>:job      qué job está usando la conversación (un job a la vez por conversación)
"""

import json
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import WatchError

COLA = "cola:tareas"
PREFIJO = "job:"
TTL_SEGUNDOS = 24 * 60 * 60  # el estado de cada job se borra solo a las 24 h
CAMPOS_JSON = ("aprobacion_pendiente", "aportes", "envio")


class Estado(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    DONE = "DONE"
    FAILED = "FAILED"


class ConversacionOcupada(Exception):
    """La conversación ya tiene un job en curso (o esperando aprobación)."""


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def clave_conversacion(conversation_id: str) -> str:
    return f"conversacion:{conversation_id}:job"


async def crear(redis: Redis, pedido: str, enviar_a: str | None, conversation_id: str | None = None) -> tuple[str, str]:
    job_id = str(uuid.uuid4())
    conversation_id = conversation_id or str(uuid.uuid4())
    # un job a la vez por conversación: dos turnos simultáneos pisarían el mismo checkpoint
    if not await redis.set(clave_conversacion(conversation_id), job_id, nx=True, ex=TTL_SEGUNDOS):
        raise ConversacionOcupada(conversation_id)

    clave = PREFIJO + job_id
    # todo en una transacción: el worker nunca puede sacar de la cola un job que todavía no tiene estado
    async with redis.pipeline(transaction=True) as pipe:
        pipe.hset(clave, mapping={"status": Estado.PENDING, "pedido": pedido, "enviar_a": enviar_a or "",
                                  "conversation_id": conversation_id, "creado": _ahora(), "actualizado": _ahora()})
        pipe.expire(clave, TTL_SEGUNDOS)
        pipe.rpush(COLA, json.dumps({"job_id": job_id, "accion": "ejecutar"}))
        await pipe.execute()
    return job_id, conversation_id


async def liberar_conversacion(redis: Redis, conversation_id: str, job_id: str) -> None:
    """Cuando el job termina (DONE o FAILED) la conversación queda libre para el próximo pedido."""
    if await redis.get(clave_conversacion(conversation_id)) == job_id:
        await redis.delete(clave_conversacion(conversation_id))


async def actualizar(redis: Redis, job_id: str, status: Estado, **campos: Any) -> None:
    valores = {k: json.dumps(v, ensure_ascii=False) if k in CAMPOS_JSON else str(v) for k, v in campos.items()}
    await redis.hset(PREFIJO + job_id, mapping={"status": status, "actualizado": _ahora(), **valores})


async def obtener(redis: Redis, job_id: str) -> dict[str, Any] | None:
    datos = await redis.hgetall(PREFIJO + job_id)
    if not datos:
        return None
    for campo in CAMPOS_JSON:
        if campo in datos:
            datos[campo] = json.loads(datos[campo])
    datos["enviar_a"] = datos.get("enviar_a") or None
    return {"job_id": job_id, **datos}


async def encolar(redis: Redis, mensaje: dict[str, Any]) -> None:
    await redis.rpush(COLA, json.dumps(mensaje, ensure_ascii=False))


async def pasar_a_reanudar(redis: Redis, job_id: str) -> bool:
    """Pasa el job de WAITING_APPROVAL a PENDING sólo si de verdad estaba esperando. Es atómico (WATCH + MULTI):
    si llegan dos aprobaciones a la vez, una sola reanuda el grafo."""
    clave = PREFIJO + job_id
    async with redis.pipeline(transaction=True) as pipe:
        while True:
            try:
                await pipe.watch(clave)
                if await pipe.hget(clave, "status") != Estado.WAITING_APPROVAL:
                    await pipe.unwatch()
                    return False
                pipe.multi()
                pipe.hset(clave, mapping={"status": Estado.PENDING, "actualizado": _ahora()})
                pipe.hdel(clave, "aprobacion_pendiente")
                await pipe.execute()
                return True
            except WatchError:
                continue  # alguien tocó el job en el medio: vuelvo a chequear
