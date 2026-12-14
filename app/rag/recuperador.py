"""Recuperación híbrida: búsqueda vectorial (Pinecone) + búsqueda léxica (BM25), fusionadas con RRF.

- La vectorial entiende sinónimos y paráfrasis ("opiniones" ≈ "reseñas").
- La léxica es mejor con números, códigos y palabras exactas ("Q3", "2025", "Nimbus Pro").
- Reciprocal Rank Fusion: cada fragmento suma peso / (60 + posición) en cada lista. Pesos 0,7 vectorial y 0,3 léxica,
  como en mi pre-entrega de RAG.
- Los filtros de metadata (tipo, año) se aplican en las dos búsquedas, antes de fusionar.
"""

import json
import re
import unicodedata
from typing import Any, Literal, Protocol

from langchain_core.embeddings import Embeddings
from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

from app.observability import tracer
from app.rag.corpus import Fragmento

PESO_DENSO, PESO_LEXICO, K_RRF = 0.7, 0.3, 60
CANDIDATOS = 10  # cuántos trae cada búsqueda antes de fusionar

TipoDocumento = Literal["ventas", "resenas", "postventa", "marketing", "mercado", "producto", "politica"]


class Indice(Protocol):
    async def consultar(self, vector: list[float], k: int, filtro: dict | None) -> list[tuple[str, float]]: ...


class FragmentoRecuperado(BaseModel):
    id: str
    doc_id: str
    titulo: str
    tipo: str
    anio: int
    texto: str
    puntaje_rrf: float = Field(description="Puntaje de la fusión (más alto = más relevante)")
    encontrado_por: list[Literal["vectorial", "lexica"]]


def tokenizar(texto: str) -> list[str]:
    sin_tildes = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"\w+", sin_tildes)


class RecuperadorHibrido:
    def __init__(self, fragmentos: list[Fragmento], indice: Indice, embeddings: Embeddings) -> None:
        self.fragmentos = {f.id: f for f in fragmentos}
        self._orden = list(self.fragmentos)
        self._bm25 = BM25Okapi([tokenizar(f.texto) for f in fragmentos])
        self.indice = indice
        self.embeddings = embeddings

    @staticmethod
    def filtro_pinecone(tipo: str | None, anio: int | None) -> dict | None:
        filtro = {}
        if tipo:
            filtro["tipo"] = {"$eq": tipo}
        if anio:
            filtro["anio"] = {"$eq": anio}
        return filtro or None

    def _cumple(self, f: Fragmento, tipo: str | None, anio: int | None) -> bool:
        return (tipo is None or f.tipo == tipo) and (anio is None or f.anio == anio)

    def buscar_lexica(self, consulta: str, tipo: str | None = None, anio: int | None = None) -> list[str]:
        puntajes = self._bm25.get_scores(tokenizar(consulta))
        candidatos = [
            (p, fid) for p, fid in zip(puntajes, self._orden) if p > 0 and self._cumple(self.fragmentos[fid], tipo, anio)
        ]
        return [fid for _, fid in sorted(candidatos, reverse=True)[:CANDIDATOS]]

    async def buscar_vectorial(self, consulta: str, tipo: str | None = None, anio: int | None = None) -> list[str]:
        vector = await self.embeddings.aembed_query(consulta)
        resultados = await self.indice.consultar(vector, CANDIDATOS, self.filtro_pinecone(tipo, anio))
        return [fid for fid, _ in resultados if fid in self.fragmentos]

    async def buscar(
        self, consulta: str, k: int = 4, tipo: str | None = None, anio: int | None = None
    ) -> list[FragmentoRecuperado]:
        # span de tipo RETRIEVER: Phoenix muestra los documentos recuperados con su puntaje
        with tracer.start_as_current_span("recuperacion_hibrida", openinference_span_kind="retriever") as span:
            span.set_input(json.dumps({"consulta": consulta, "k": k, "tipo": tipo, "anio": anio}, ensure_ascii=False))
            vectorial = await self.buscar_vectorial(consulta, tipo, anio)
            lexica = self.buscar_lexica(consulta, tipo, anio)

            puntajes: dict[str, float] = {}
            por: dict[str, list[str]] = {}
            for nombre, peso, ranking in (("vectorial", PESO_DENSO, vectorial), ("lexica", PESO_LEXICO, lexica)):
                for posicion, fid in enumerate(ranking, start=1):
                    puntajes[fid] = puntajes.get(fid, 0.0) + peso / (K_RRF + posicion)
                    por.setdefault(fid, []).append(nombre)

            mejores = sorted(puntajes, key=puntajes.get, reverse=True)[:k]
            resultado = [
                FragmentoRecuperado(**self.fragmentos[fid].model_dump(include={"id", "doc_id", "titulo", "tipo", "anio", "texto"}),
                                    puntaje_rrf=round(puntajes[fid], 5), encontrado_por=por[fid])
                for fid in mejores
            ]
            _documentos_en_span(span, resultado)
            return resultado


def _documentos_en_span(span: Any, fragmentos: list[FragmentoRecuperado]) -> None:
    for i, f in enumerate(fragmentos):
        span.set_attribute(f"retrieval.documents.{i}.document.id", f.id)
        span.set_attribute(f"retrieval.documents.{i}.document.content", f.texto)
        span.set_attribute(f"retrieval.documents.{i}.document.score", f.puntaje_rrf)
        span.set_attribute(f"retrieval.documents.{i}.document.metadata",
                           json.dumps({"doc_id": f.doc_id, "tipo": f.tipo, "anio": f.anio, "encontrado_por": f.encontrado_por}))
