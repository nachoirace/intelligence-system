"""Exporta de Phoenix un resumen de cada traza del proyecto (una por ejecución del grafo) a pruebas/trazas.md:
conversación (sesión), latencia, tokens, costo, cuántas llamadas al LLM y búsquedas RAG tuvo y por qué nodos pasó.
Sirve como evidencia en texto de lo que se ve en el dashboard.

    python -m scripts.exportar_trazas
"""

import os
from collections import Counter
from pathlib import Path

import httpx
from dotenv import load_dotenv

SALIDA = Path(__file__).resolve().parent.parent / "pruebas" / "trazas.md"
NODOS = ("supervisor", "investigador", "analista", "sintesis", "aprobacion_humana")

CONSULTA = """
query($id: ID!) { node(id: $id) { ... on Project {
  traceCount
  costSummary { total { cost tokens } }
  p50: latencyMsQuantile(probability: 0.5)
  p95: latencyMsQuantile(probability: 0.95)
  spans(first: 1000, sort: {col: startTime, dir: asc}) { edges { node {
    name spanKind parentId latencyMs cumulativeTokenCountTotal startTime input { value } context { spanId }
    trace { traceId session { sessionId } costSummary { total { cost } } }
  } } }
} } }"""


def main() -> None:
    load_dotenv()
    base = os.getenv("PHOENIX_COLLECTOR_ENDPOINT", "http://localhost:6006")
    proyecto = os.getenv("PHOENIX_PROJECT_NAME", "intelligence-system")
    proyectos = httpx.post(f"{base}/graphql", json={"query": "{ projects { edges { node { id name } } } }"}).json()
    pid = next(e["node"]["id"] for e in proyectos["data"]["projects"]["edges"] if e["node"]["name"] == proyecto)
    datos = httpx.post(f"{base}/graphql", json={"query": CONSULTA, "variables": {"id": pid}}, timeout=60).json()
    p = datos["data"]["node"]
    spans = [e["node"] for e in p["spans"]["edges"]]

    por_traza: dict[str, list[dict]] = {}
    for s in spans:
        por_traza.setdefault(s["trace"]["traceId"], []).append(s)

    filas = []
    for ss in por_traza.values():
        raiz = next(s for s in ss if s["parentId"] is None)
        tipos = Counter(s["spanKind"] for s in ss)
        # los nodos del grafo son los hijos directos de "orquestador"
        orquestador = next((s for s in ss if s["name"] == "orquestador"), None)
        nodos = [s["name"] for s in ss
                 if orquestador and s["name"] in NODOS and s["parentId"] == orquestador["context"]["spanId"]]
        sesion = (raiz["trace"]["session"] or {}).get("sessionId", "—")
        costo = raiz["trace"]["costSummary"]["total"]["cost"] or 0
        filas.append((raiz["startTime"], sesion[:8], raiz["input"]["value"], raiz["latencyMs"] / 1000,
                      raiz["cumulativeTokenCountTotal"] or 0, costo, tipos.get("llm", 0), tipos.get("retriever", 0),
                      " → ".join(nodos) or "—"))

    texto = [
        f"# Trazas en Phoenix (proyecto `{proyecto}`)", "",
        f"- Trazas: {p['traceCount']} · tokens: {p['costSummary']['total']['tokens']:,.0f} · "
        f"costo total: US$ {p['costSummary']['total']['cost']:.4f}",
        f"- Latencia: p50 {p['p50'] / 1000:.1f} s · p95 {p['p95'] / 1000:.1f} s", "",
        "| Inicio (UTC) | Conversación | Job | Latencia | Tokens | Costo (US$) | Llamadas LLM | Búsquedas RAG | Nodos |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for inicio, sesion, entrada, lat, tok, costo, llm, rag, nodos in sorted(filas):
        accion = "reanudación (aprobado)" if "reanudar" in entrada else "ejecución"
        texto.append(f"| {inicio[11:19]} | `{sesion}` | {accion} | {lat:.1f} s | {tok:,.0f} | {costo:.4f} | {llm} | {rag} | {nodos} |")
    SALIDA.write_text("\n".join(texto) + "\n", encoding="utf-8")
    print("\n".join(texto))


if __name__ == "__main__":
    main()
