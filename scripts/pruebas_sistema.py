"""Las 5 pruebas del sistema contra la API levantada. Cada una deja su traza en Phoenix y el resumen queda en
pruebas/resultados.md.

    python -m scripts.pruebas_sistema              # contra http://localhost:8000
    python -m scripts.pruebas_sistema --url http://localhost:8000

1. RAG + cálculo           2. RAG + sentimiento (dos años)      3. Conversación de dos turnos (memoria)
4. Tarea crítica: pausa → aprobación → envío                     5. Pregunta que no está en la base
Las 1, 2, 3 (primer turno), 4 y 5 se mandan juntas (concurrentes); el segundo turno de la 3 va cuando termina el primero.
"""

import argparse
import asyncio
import time
from pathlib import Path

import httpx

FINALES = {"DONE", "FAILED", "WAITING_APPROVAL"}
SALIDA = Path(__file__).resolve().parent.parent / "pruebas" / "resultados.md"

PRUEBAS = {
    "1. RAG + cálculo": {"pedido": "¿Cuánto crecieron las ventas de Aura X de 2024 a 2025, en unidades y en facturación?"},
    "2. RAG + sentimiento": {"pedido": "¿Mejoró o empeoró la opinión de los clientes entre 2024 y 2025? Analizá las reseñas de los dos años."},
    "3. Conversación (turno 1)": {"pedido": "¿Cuántas devoluciones hubo en 2025, por qué motivos y cuánto le costaron a la empresa los reemplazos?"},
    "4. Tarea crítica (HITL)": {"pedido": "Prepará un resumen de la inversión en marketing 2025 y del resultado de ventas del Q4 para gerencia.",
                                "enviar_a": "gerencia@aurax.com"},
    "5. Fuera de la base": {"pedido": "¿Cuántas unidades de Aura X se vendieron en 2023?"},
}
SEGUIMIENTO = "¿Y cómo se compara con 2024?"


async def esperar(cliente: httpx.AsyncClient, job_id: str) -> dict:
    while True:
        job = (await cliente.get(f"/tasks/{job_id}")).json()
        if job["status"] in FINALES:
            return job
        await asyncio.sleep(1)


async def correr(cliente: httpx.AsyncClient, nombre: str, cuerpo: dict) -> dict:
    inicio = time.perf_counter()
    creado = (await cliente.post("/tasks", json=cuerpo)).raise_for_status().json()
    job = await esperar(cliente, creado["job_id"])
    if job["status"] == "WAITING_APPROVAL":
        print(f"[{nombre}] pausado esperando aprobación; borrador para {job['aprobacion_pendiente']['destinatario']}")
        # en la prueba aprueba el script; en el uso real lo hace una persona con POST /tasks/{id}/approve
        await cliente.post(f"/tasks/{creado['job_id']}/approve",
                           json={"aprobado": True, "comentario": "Aprobado en la prueba del sistema"})
        job = await esperar(cliente, creado["job_id"])
        job["paso_por_aprobacion"] = True
    job["segundos"] = time.perf_counter() - inicio
    print(f"[{nombre}] {job['status']} en {job['segundos']:.1f} s")
    return job


def bloque(nombre: str, pedido: str, job: dict) -> str:
    herramientas = [h for a in job.get("aportes", []) for h in a["herramientas"]]
    lineas = [
        f"## {nombre}", "", f"**Pedido:** {pedido}", "",
        f"- Estado: **{job['status']}** en {job['segundos']:.1f} s · job `{job['job_id']}` · conversación `{job['conversation_id']}`",
        f"- Agentes: {' → '.join(a['agente'] for a in job.get('aportes', [])) or '—'}",
    ]
    if job.get("paso_por_aprobacion"):
        lineas.append(f"- Aprobación humana: pausado en WAITING_APPROVAL → aprobado → envío `{job.get('envio')}`")
    lineas += ["- Herramientas:", *[f"  - `{h}`" for h in herramientas]]
    lineas += ["", "**Respuesta:**", "", job.get("resultado") or f"Error: {job.get('error')}", ""]
    return "\n".join(lineas)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8000")
    args = parser.parse_args()

    async with httpx.AsyncClient(base_url=args.url, timeout=30) as cliente:
        inicio = time.perf_counter()
        resultados = dict(zip(PRUEBAS, await asyncio.gather(*(correr(cliente, n, c) for n, c in PRUEBAS.items()))))
        conversacion = resultados["3. Conversación (turno 1)"]["conversation_id"]
        resultados["3. Conversación (turno 2)"] = await correr(
            cliente, "3. Conversación (turno 2)", {"pedido": SEGUIMIENTO, "conversation_id": conversacion})
        historial = (await cliente.get(f"/conversations/{conversacion}")).json()
        total = time.perf_counter() - inicio

    pedidos = {**{n: c["pedido"] for n, c in PRUEBAS.items()}, "3. Conversación (turno 2)": SEGUIMIENTO}
    orden = ["1. RAG + cálculo", "2. RAG + sentimiento", "3. Conversación (turno 1)", "3. Conversación (turno 2)",
             "4. Tarea crítica (HITL)", "5. Fuera de la base"]
    texto = [
        "# Resultados de las pruebas del sistema", "",
        "Generado con `python -m scripts.pruebas_sistema` contra la API levantada (las trazas de cada prueba están en "
        "Phoenix, proyecto `intelligence-system`).", "",
        f"- Pruebas: {len(orden)} ejecuciones del grafo · tiempo total {total:.1f} s",
        f"- Estados: {', '.join(f'{n.split(' ')[0]} {resultados[n]['status']}' for n in orden)}",
        f"- `GET /conversations/{conversacion}` devuelve {len(historial['turnos'])} turnos (sale del checkpointer en Redis)", "",
    ]
    texto += [bloque(n, pedidos[n], resultados[n]) for n in orden]
    SALIDA.write_text("\n".join(texto), encoding="utf-8")
    print(f"\nResumen en {SALIDA.relative_to(SALIDA.parent.parent)} (tiempo total {total:.1f} s)")


if __name__ == "__main__":
    asyncio.run(main())
