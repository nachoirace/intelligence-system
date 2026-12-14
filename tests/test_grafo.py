"""El grafo de agentes: herramientas, delegación con RAG, contexto mínimo, refinamiento, límite de pasos y
conversaciones de varios turnos."""

import operator
import typing

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import MessagesState

from app.agents import analizar_sentimiento, calcular, crear_analista, crear_investigador
from app.graph import MAX_PASOS, config_de_conversacion, construir_grafo, entrada_del_turno
from app.hitl import es_critica
from app.state import OrquestadorState
from tests.conftest import decision, guion, guion_completo, pide

PEDIDO = "¿Cuánto crecieron las ventas en unidades de 2024 a 2025?"


async def no_enviar(destinatario: str, informe: str) -> None:
    raise AssertionError("sin aprobación no se tiene que mandar nada")


def texto_de(mensajes) -> str:
    return "\n".join(str(m.content) for m in mensajes)


async def correr(modelo, recuperador, pedido=PEDIDO, checkpointer=None, conversacion="c1"):
    grafo = construir_grafo(modelo, checkpointer, no_enviar, recuperador)
    return await grafo.ainvoke(entrada_del_turno(pedido), config_de_conversacion(conversacion, "job"))


# --- Herramientas del analista ----------------------------------------------------------------------------


@pytest.mark.parametrize("expresion", ["__import__('os').system('ls')", "2 ** 1000", "1 / 0"])
async def test_calcular_rechaza_lo_que_no_es_aritmetica(expresion):
    assert "error" in await calcular.ainvoke({"expresion": expresion})


async def test_calcular_y_sentimiento_devuelven_salidas_validadas():
    assert (await calcular.ainvoke({"expresion": "284 * 21000"})) == {
        "expresion": "284 * 21000", "resultado": 5964000.0, "resultado_texto": "5.964.000"}
    assert (await calcular.ainvoke({"expresion": "(7100 - 6200) / 6200 * 100"}))["resultado_texto"] == "14,52"
    r = await analizar_sentimiento.ainvoke({"textos": ["Excelente, los recomiendo.", "Pésima. No los recomiendo."]})
    assert [d["sentimiento"] for d in r["detalle"]] == ["positivo", "negativo"]
    assert r["resumen"]["porcentaje"] == {"positivo": 50.0, "negativo": 50.0, "neutro": 0.0}


def test_cada_agente_tiene_herramientas_acotadas(recuperador):
    modelo = guion([], [])
    assert set(crear_investigador(modelo, recuperador).nodes["tools"].bound.tools_by_name) == {"buscar_conocimiento"}
    assert set(crear_analista(modelo).nodes["tools"].bound.tools_by_name) == {"calcular", "analizar_sentimiento"}


# --- Estado y grafo ---------------------------------------------------------------------------------------


def test_estado():
    assert MessagesState in OrquestadorState.__orig_bases__
    assert operator.add in typing.get_type_hints(OrquestadorState, include_extras=True)["aportes"].__metadata__
    assert {"next_agent", "task_completed", "enviar_a", "envio"} <= set(OrquestadorState.__annotations__)


def test_estructura_del_grafo(recuperador):
    grafo = construir_grafo(guion([], []), None, no_enviar, recuperador).get_graph()
    assert set(grafo.nodes) == {"__start__", "supervisor", "investigador", "analista", "sintesis",
                                "aprobacion_humana", "__end__"}
    aristas = {(a.source, a.target, a.conditional) for a in grafo.edges}
    for destino in ("investigador", "analista", "sintesis"):
        assert ("supervisor", destino, True) in aristas
    assert ("investigador", "supervisor", False) in aristas and ("analista", "supervisor", False) in aristas
    assert ("sintesis", "aprobacion_humana", True) in aristas and ("sintesis", "__end__", True) in aristas


def test_que_tarea_es_critica():
    assert es_critica({"enviar_a": "gerencia@empresa.com"}) is True
    assert es_critica({"enviar_a": None}) is False


# --- Flujo ------------------------------------------------------------------------------------------------


async def test_delegacion_con_rag(recuperador):
    modelo = guion_completo()
    final = await correr(modelo, recuperador)
    assert [a["agente"] for a in final["aportes"]] == ["investigador", "analista"]
    assert final["aportes"][0]["herramientas"] == ["buscar_conocimiento(consulta='unidades vendidas', tipo='ventas')"]
    # el resultado real del RAG le llegó al investigador (ToolMessage con los fragmentos de ventas)
    assert "VENT-2025" in texto_de(modelo.recibido_por_agentes[1])
    assert final["messages"][-1].name == "sintesis" and final["task_completed"] is True


async def test_contexto_minimo_para_cada_especialista(recuperador):
    modelo = guion_completo()
    await correr(modelo, recuperador)
    entrada_investigador = texto_de(modelo.recibido_por_agentes[0])
    entrada_analista = texto_de(modelo.recibido_por_agentes[2])
    assert "Buscá las ventas" in entrada_investigador and PEDIDO not in entrada_investigador
    assert "2024: 6200 unidades [VENT-2024]" in entrada_analista and PEDIDO not in entrada_analista


async def test_el_supervisor_pide_refinar(recuperador):
    modelo = guion(
        [decision("investigador", "Buscá ventas."), decision("analista", "Calculá."),
         decision("analista", "Usaste 6000 pero el investigador trajo 6200: recalculá."), decision("FINALIZAR")],
        [AIMessage("2024: 6200 [VENT-2024]. 2025: 7100 [VENT-2025]."), AIMessage("+18,33% (6000 → 7100)"),
         AIMessage("+14,52% (6200 → 7100)"), AIMessage("Crecieron 14,52%.")],
    )
    final = await correr(modelo, recuperador)
    assert [a["agente"] for a in final["aportes"]] == ["investigador", "analista", "analista"]
    assert "recalculá" in texto_de(modelo.recibido_por_agentes[2])


async def test_limite_de_pasos(recuperador):
    modelo = guion(
        [decision("investigador", "Buscá de nuevo.") for _ in range(MAX_PASOS)],
        [AIMessage(f"Nada nuevo ({i}).") for i in range(MAX_PASOS)] + [AIMessage("Respuesta parcial.")],
    )
    final = await correr(modelo, recuperador)
    assert len(modelo.recibido_por_supervisor) == MAX_PASOS
    assert final["messages"][-1].content == "Respuesta parcial."


# --- Conversación de varios turnos -----------------------------------------------------------------------------


async def test_segundo_turno_ve_la_conversacion_y_solo_sus_aportes(recuperador):
    checkpointer = InMemorySaver()
    await correr(guion_completo(), recuperador, checkpointer=checkpointer, conversacion="conv")

    segundo = guion(
        [decision("investigador", "Buscá las devoluciones de 2025."), decision("FINALIZAR")],
        [pide("buscar_conocimiento", {"consulta": "devoluciones", "anio": 2025}, "c9"),
         AIMessage("284 devoluciones en 2025 [DEV-2025]."), AIMessage("En 2025 hubo 284 devoluciones [DEV-2025].")],
    )
    final = await correr(segundo, recuperador, pedido="¿Y cuántas devoluciones hubo ese año?",
                         checkpointer=checkpointer, conversacion="conv")

    consulta = texto_de(segundo.recibido_por_supervisor[0])
    assert "Conversación anterior" in consulta and PEDIDO in consulta and "14,52%" in consulta
    assert "Pedido actual del usuario:\n¿Y cuántas devoluciones hubo ese año?" in consulta
    assert "(todavía no hay aportes)" in consulta  # los aportes del turno 1 no se mezclan con los del turno 2
    assert [(a["agente"], a["turno"]) for a in final["aportes"]] == [("investigador", 1), ("analista", 1), ("investigador", 2)]
    assert "Conversación anterior" in texto_de(segundo.recibido_por_agentes[-1])  # la síntesis también la ve


async def test_numeros_inventados_por_el_analista_quedan_marcados(recuperador):
    modelo = guion(
        [decision("investigador", "Buscá las ventas del Q4 2025."), decision("analista", "Calculá la facturación del Q4."),
         decision("FINALIZAR")],
        [AIMessage("Q4 2025: 2610 unidades [VENT-2025]."),
         pide("calcular", {"expresion": "2610 * 15000"}, "c1"), AIMessage("Facturación Q4: 39.150.000"),
         AIMessage("No hay precio en los datos.")],
    )
    final = await correr(modelo, recuperador)
    analista = final["aportes"][1]
    assert analista["advertencias"] and "15000" in analista["advertencias"][0]
    # el supervisor la ve en su siguiente decisión (y la rúbrica le dice que lo mande a corregir)
    assert "⚠ ADVERTENCIA" in texto_de(modelo.recibido_por_supervisor[-1])
