"""Evalúa la recuperación con el golden set (data/golden_set.json): Hit@4 y MRR de la búsqueda vectorial sola, la
léxica sola, la híbrida (RRF) y la híbrida con los filtros de metadata que corresponden a cada pregunta (como la usa
el investigador). Usa Pinecone y los embeddings reales; el resumen queda en pruebas/evaluacion_rag.md.

    python -m scripts.evaluar_rag
"""

import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from app.config import RAIZ, cargar_config
from app.rag.corpus import cargar_corpus
from app.rag.indice import IndicePinecone
from app.rag.recuperador import RecuperadorHibrido
from app.recursos import crear_embeddings

K = 4
SALIDA = RAIZ / "pruebas" / "evaluacion_rag.md"


def metricas(rankings: list[list[str]], esperados: list[list[str]]) -> tuple[float, float]:
    hits, rr = 0, 0.0
    for docs, esperado in zip(rankings, esperados):
        posiciones = [i for i, d in enumerate(docs[:K], start=1) if d in esperado]
        hits += bool(posiciones)
        rr += 1 / posiciones[0] if posiciones else 0
    return hits / len(rankings), rr / len(rankings)


async def main() -> None:
    load_dotenv()
    cfg = cargar_config()
    golden = json.loads((RAIZ / "data" / "golden_set.json").read_text(encoding="utf-8"))
    indice = IndicePinecone(cfg)
    await indice.abrir()
    try:
        rec = RecuperadorHibrido(cargar_corpus(cfg.carpeta_conocimiento), indice, crear_embeddings(cfg))
        doc = lambda ids: [rec.fragmentos[i].doc_id for i in ids]  # noqa: E731
        vectorial, lexica, hibrida, filtrada = [], [], [], []
        for g in golden:
            vectorial.append(doc(await rec.buscar_vectorial(g["pregunta"])))
            lexica.append(doc(rec.buscar_lexica(g["pregunta"])))
            hibrida.append([f.doc_id for f in await rec.buscar(g["pregunta"], k=K)])
            filtrada.append([f.doc_id for f in await rec.buscar(g["pregunta"], k=K, **g["filtros"])])
    finally:
        await indice.cerrar()

    esperados = [g["docs"] for g in golden]
    filas = [(n, *metricas(r, esperados)) for n, r in (
        ("vectorial", vectorial), ("léxica (BM25)", lexica), ("híbrida (RRF)", hibrida),
        ("híbrida + filtros de metadata", filtrada))]
    texto = [f"# Evaluación del RAG ({len(golden)} preguntas del golden set, top-{K})", "",
             "| Búsqueda | Hit@4 | MRR |", "|---|---|---|",
             *[f"| {n} | {h:.0%} | {m:.2f} |" for n, h, m in filas], "",
             "| Pregunta | Esperado | Híbrida (top-4) | Con filtros (top-4) |", "|---|---|---|---|",
             *[f"| {g['pregunta']} | {', '.join(g['docs'])} | {', '.join(h)} | {', '.join(f)} |"
               for g, h, f in zip(golden, hibrida, filtrada)]]
    SALIDA.write_text("\n".join(texto) + "\n", encoding="utf-8")
    print("\n".join(texto[:8]))


if __name__ == "__main__":
    asyncio.run(main())
