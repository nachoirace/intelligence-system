"""El índice vectorial en Pinecone, con el cliente async oficial (AsyncPinecone). Un solo cliente para toda la vida
de la app: se abre en el arranque y se cierra al apagar."""

import logging
from typing import Any

from pinecone import AsyncPinecone, ServerlessSpec

from app.config import Config

log = logging.getLogger(__name__)


class IndicePinecone:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._pc: AsyncPinecone | None = None
        self._indice = None

    async def abrir(self, crear_si_falta: bool = False) -> None:
        self._pc = AsyncPinecone(api_key=self.cfg.pinecone_api_key)
        if not await self._pc.has_index(self.cfg.pinecone_index):
            if not crear_si_falta:
                raise RuntimeError(f"No existe el índice '{self.cfg.pinecone_index}' en Pinecone (corré la ingesta)")
            log.info("Creando el índice serverless %s", self.cfg.pinecone_index)
            await self._pc.create_index(
                name=self.cfg.pinecone_index,
                dimension=self.cfg.embedding_dimension,  # tiene que coincidir con el modelo de embeddings
                metric="cosine",
                spec=ServerlessSpec(cloud=self.cfg.pinecone_cloud, region=self.cfg.pinecone_region),
            )
        self._indice = await self._pc.index(name=self.cfg.pinecone_index)

    async def cerrar(self) -> None:
        if self._indice is not None:
            await self._indice.close()
        if self._pc is not None:
            await self._pc.close()

    async def contar(self) -> int:
        stats = await self._indice.describe_index_stats()
        ns = (stats.namespaces or {}).get(self.cfg.pinecone_namespace)
        return int(ns.vector_count) if ns else 0

    async def subir(self, vectores: list[dict[str, Any]]) -> None:
        await self._indice.upsert(vectors=vectores, namespace=self.cfg.pinecone_namespace, show_progress=False)

    async def consultar(self, vector: list[float], k: int, filtro: dict | None) -> list[tuple[str, float]]:
        r = await self._indice.query(
            vector=vector, top_k=k, filter=filtro or None, namespace=self.cfg.pinecone_namespace,
            include_metadata=False,  # el texto ya lo tengo en memoria (lo necesita el BM25 igual)
        )
        return [(m.id, float(m.score)) for m in r.matches]
