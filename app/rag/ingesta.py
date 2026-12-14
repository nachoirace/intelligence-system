"""Ingesta: documentos → fragmentos → embeddings → Pinecone (con su metadata).

    python -m app.rag.ingesta              # sube (o actualiza) todos los fragmentos
    python -m app.rag.ingesta --si-falta   # sólo si el namespace está vacío (es lo que hace la API al arrancar)

Es idempotente: cada fragmento tiene un id fijo (<doc_id>-c<n>), así que volver a correrla pisa los mismos vectores.
"""

import argparse
import asyncio
import logging

from langchain_core.embeddings import Embeddings

from app.config import Config
from app.rag.corpus import Fragmento, cargar_corpus

log = logging.getLogger(__name__)
LOTE = 50


async def ingestar(fragmentos: list[Fragmento], indice, embeddings: Embeddings) -> int:
    for i in range(0, len(fragmentos), LOTE):
        lote = fragmentos[i : i + LOTE]
        vectores = await embeddings.aembed_documents([f.texto for f in lote])
        await indice.subir([{"id": f.id, "values": v, "metadata": f.metadata()} for f, v in zip(lote, vectores)])
    return len(fragmentos)


async def asegurar_indice(cfg: Config, indice, embeddings: Embeddings, fragmentos: list[Fragmento]) -> int:
    """Si el namespace está vacío, carga la base de conocimiento. Devuelve cuántos vectores hay."""
    actuales = await indice.contar()
    if actuales == 0:
        log.info("El namespace '%s' está vacío: subo %d fragmentos", cfg.pinecone_namespace, len(fragmentos))
        await ingestar(fragmentos, indice, embeddings)
        for _ in range(30):  # Pinecone serverless tarda unos segundos en mostrar los vectores nuevos
            actuales = await indice.contar()
            if actuales >= len(fragmentos):
                break
            await asyncio.sleep(2)
    return actuales


async def main() -> None:
    from dotenv import load_dotenv

    from app.config import cargar_config
    from app.rag.indice import IndicePinecone
    from app.recursos import crear_embeddings

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Carga la base de conocimiento en Pinecone")
    parser.add_argument("--si-falta", action="store_true", help="sólo si el namespace está vacío")
    args = parser.parse_args()

    cfg = cargar_config()
    fragmentos = cargar_corpus(cfg.carpeta_conocimiento)
    indice = IndicePinecone(cfg)
    await indice.abrir(crear_si_falta=True)
    try:
        if args.si_falta:
            total = await asegurar_indice(cfg, indice, crear_embeddings(cfg), fragmentos)
        else:
            await ingestar(fragmentos, indice, crear_embeddings(cfg))
            total = len(fragmentos)
        print(f"Listo: {total} vectores en {cfg.pinecone_index}/{cfg.pinecone_namespace}")
    finally:
        await indice.cerrar()


if __name__ == "__main__":
    asyncio.run(main())
