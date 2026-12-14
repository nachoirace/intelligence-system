"""Fixtures compartidas. Nada usa red ni API keys:
- Redis falso (fakeredis)
- un índice vectorial en memoria con la misma interfaz que IndicePinecone (similitud coseno + filtros de metadata)
- embeddings deterministas falsos sobre los documentos reales de data/conocimiento
- un chat model falso que sigue un guion
"""

import math
from typing import Any

import pytest
from fakeredis import FakeAsyncRedis
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from app.config import RAIZ
from app.graph import DecisionSupervisor
from app.rag.corpus import cargar_corpus
from app.rag.ingesta import ingestar
from app.rag.recuperador import RecuperadorHibrido

CARPETA = RAIZ / "data" / "conocimiento"


class IndiceEnMemoria:
    """Misma interfaz que IndicePinecone (contar / subir / consultar), con coseno y filtros $eq."""

    def __init__(self) -> None:
        self.vectores: dict[str, tuple[list[float], dict]] = {}
        self.consultas: list[dict] = []

    async def contar(self) -> int:
        return len(self.vectores)

    async def subir(self, vectores: list[dict[str, Any]]) -> None:
        for v in vectores:
            self.vectores[v["id"]] = (v["values"], v["metadata"])

    async def consultar(self, vector: list[float], k: int, filtro: dict | None) -> list[tuple[str, float]]:
        self.consultas.append({"k": k, "filtro": filtro})

        def cumple(meta: dict) -> bool:
            return all(meta.get(campo) == cond["$eq"] for campo, cond in (filtro or {}).items())

        def coseno(a: list[float], b: list[float]) -> float:
            return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))

        candidatos = [(coseno(vector, v), i) for i, (v, meta) in self.vectores.items() if cumple(meta)]
        return [(i, s) for s, i in sorted(candidatos, reverse=True)[:k]]


@pytest.fixture
def fragmentos():
    return cargar_corpus(CARPETA)


@pytest.fixture
async def recuperador(fragmentos):
    indice, embeddings = IndiceEnMemoria(), DeterministicFakeEmbedding(size=32)
    await ingestar(fragmentos, indice, embeddings)
    return RecuperadorHibrido(fragmentos, indice, embeddings)


class ModeloDeGuion(GenericFakeChatModel):
    """Para los agentes devuelve los mensajes del guion en orden; para el supervisor, las decisiones en orden."""

    decisiones: list[DecisionSupervisor] = []
    recibido_por_supervisor: list[list[BaseMessage]] = []
    recibido_por_agentes: list[Any] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ModeloDeGuion":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> RunnableLambda:
        async def decidir(mensajes: list[BaseMessage]) -> DecisionSupervisor:
            self.recibido_por_supervisor.append(list(mensajes))
            return self.decisiones.pop(0)

        return RunnableLambda(decidir)

    async def ainvoke(self, input: Any, *args: Any, **kwargs: Any) -> AIMessage:
        self.recibido_por_agentes.append(list(input) if isinstance(input, list) else input)
        return await super().ainvoke(input, *args, **kwargs)


def guion(decisiones: list[DecisionSupervisor], mensajes: list[AIMessage]) -> ModeloDeGuion:
    return ModeloDeGuion(messages=iter(mensajes), decisiones=decisiones, recibido_por_supervisor=[], recibido_por_agentes=[])


def decision(siguiente: str, instruccion: str = "") -> DecisionSupervisor:
    return DecisionSupervisor(evaluacion="evaluación de prueba", siguiente=siguiente, instruccion=instruccion)


def pide(nombre: str, args: dict[str, Any], id_: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": nombre, "args": args, "id": id_}])


def guion_completo(sintesis: str = "Las ventas crecieron un 14,52%: de 6.200 a 7.100 unidades [VENT-2024] [VENT-2025].") -> ModeloDeGuion:
    """supervisor → investigador (RAG) → supervisor → analista (calcula) → supervisor → FINALIZAR → síntesis."""
    return guion(
        [
            decision("investigador", "Buscá las ventas en unidades de 2024 y 2025."),
            decision("analista", "Calculá la variación porcentual de unidades 2024 → 2025."),
            decision("FINALIZAR"),
        ],
        [
            pide("buscar_conocimiento", {"consulta": "unidades vendidas", "tipo": "ventas"}, "c1"),
            AIMessage("2024: 6200 unidades [VENT-2024]. 2025: 7100 unidades [VENT-2025]."),
            pide("calcular", {"expresion": "(7100 - 6200) / 6200 * 100"}, "c2"),
            AIMessage("Variación: +14,52% (6200 → 7100) [VENT-2024] [VENT-2025]."),
            AIMessage(sintesis),
        ],
    )


@pytest.fixture
async def redis():
    cliente = FakeAsyncRedis(decode_responses=True)
    yield cliente
    await cliente.flushall()
    await cliente.aclose()
