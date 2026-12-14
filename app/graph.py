"""El grafo de agentes: supervisor + investigador (RAG) + analista + síntesis + aprobación humana.

    START → supervisor ──→ investigador ──┐
              ▲  │ └────→ analista ──────┤
              └──┼───────────────────────┘   (los especialistas siempre vuelven al supervisor)
                 └──(FINALIZAR)──→ sintesis ──(¿tarea crítica?)──→ aprobacion_humana → END
                                          └───────(no)──────────→ END

Cada conversación es un thread del checkpointer: los turnos anteriores quedan guardados (en Redis en la API) y el
supervisor y la síntesis los ven para entender preguntas de seguimiento ("¿y en 2024?").
"""

from typing import Any, Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, Field

from app.agents import crear_analista, crear_investigador
from app.hitl import Enviador, crear_nodo_aprobacion, ruta_post_sintesis
from app.rag.recuperador import RecuperadorHibrido
from app.state import Aporte, OrquestadorState
from app.validacion import numeros_sin_origen, resultados_de_calculos

MAX_PASOS = 6           # decisiones del supervisor por pedido: después de esto finaliza sí o sí
RECURSION_LIMIT = 40    # red de seguridad de LangGraph (cada agente interno también cuenta pasos)
TURNOS_DE_CONTEXTO = 3  # cuántos turnos anteriores de la conversación ven el supervisor y la síntesis

SUPERVISOR_PROMPT = """Sos el supervisor de un equipo de análisis. No investigás ni calculás: decidís quién trabaja \
y controlás la calidad antes de entregar.

Equipo:
- investigador: busca en la base de conocimiento de la empresa con RAG (ventas, reseñas, devoluciones, marketing, \
competencia, ficha técnica, garantía) y devuelve los datos con el id del documento. No calcula.
- analista: hace cálculos con una calculadora y análisis de sentimiento de reseñas, sobre los datos del \
investigador (los recibe automáticamente). No busca.

Rúbrica: sólo podés elegir FINALIZAR si se cumplen TODAS:
1. Cada parte del pedido tiene datos del investigador con el documento de origen.
2. Todo número derivado que la respuesta necesite (diferencias absolutas, variaciones porcentuales, totales, costos) \
lo calculó el analista con su herramienta.
3. Los valores de origen que usó el analista coinciden con los que trajo el investigador (sin contradicciones) y el \
último aporte del analista NO tiene una ⚠ ADVERTENCIA de números sin origen. Si la tiene, mandalo a rehacer las \
cuentas sólo con los datos del investigador (y si falta un dato, que lo pida el investigador o que se aclare que falta).
4. Si el pedido incluye opiniones o reseñas, el analista las procesó con analizar_sentimiento.

Si algo no se cumple, mandá al especialista que corresponda a completar o corregir, diciendo exactamente qué falta \
o qué está mal. Si el analista dice que le faltan datos, los tiene que traer el investigador: no le repitas el pedido \
al analista. Nunca mandes la misma instrucción dos veces al mismo especialista. Si el investigador dice que un dato no está, pedile UNA búsqueda más amplia (sin filtro de tipo, con \
otras palabras) antes de darlo por inexistente; si tampoco aparece, no insistas: finalizá y la respuesta va a aclarar \
ese faltante. Nunca pidas estimaciones, proyecciones ni supuestos para completar un dato que no está en la base.
La redacción final (resumen, conclusiones, recomendación) la escribe la síntesis después de FINALIZAR: no se la \
pidas a los especialistas.
La instrucción tiene que ser autocontenida: el especialista NO ve la conversación ni tus evaluaciones. Si el pedido \
se apoya en la conversación anterior ("¿y en 2024?", "comparalo con lo anterior"), escribí en la instrucción todo el \
contexto que haga falta y pedile al investigador que vuelva a traer TAMBIÉN los datos del turno anterior: el analista \
sólo puede usar lo que trae el investigador en este pedido."""

SINTESIS_PROMPT = """Escribí la respuesta final para el usuario usando SÓLO los aportes de los especialistas de este \
pedido (y, si el pedido se refiere a algo anterior, la conversación previa).
- Respondé todo lo que pidió, en español, claro y breve (podés usar viñetas).
- Citá el documento de origen de los datos con su id entre corchetes, por ejemplo [VENT-2025]. Sólo ids de \
documentos: nunca [1], [análisis] ni nombres de agentes.
- Copiá los números exactamente como vienen en los aportes (los del analista ya tienen separador de miles, ej. \
319.500.000). Los datos de origen escribilos con punto de miles (7100 → 7.100).
- No hagas cuentas nuevas: si falta una diferencia, un total o un costo que no está en los aportes, no lo calcules \
ni lo estimes.
- Contestá sólo lo que se pidió: no agregues notas sobre datos que nadie pidió.
- Si falta información o un especialista no la encontró, decilo; no completes con datos propios."""


class DecisionSupervisor(BaseModel):
    evaluacion: str = Field(description="Qué aportó cada especialista hasta ahora y qué punto de la rúbrica falta (breve).")
    siguiente: Literal["investigador", "analista", "FINALIZAR"] = Field(description="Quién trabaja ahora, o FINALIZAR.")
    instruccion: str = Field(
        default="",
        description="Tarea concreta y autocontenida para el especialista elegido. Vacía si es FINALIZAR.",
    )


def _es_del_usuario(m: Any) -> bool:
    return isinstance(m, HumanMessage) and not m.name


def turno_actual(state: OrquestadorState) -> int:
    """Número de turno de la conversación (1, 2, 3...): cuántos pedidos hizo el usuario."""
    return sum(_es_del_usuario(m) for m in state["messages"])


def pedido_del_usuario(state: OrquestadorState) -> str:
    # el pedido de este turno es el último mensaje del usuario (los demás mensajes son de los agentes)
    return next(m.content for m in reversed(state["messages"]) if _es_del_usuario(m))


def turnos_anteriores(state: OrquestadorState) -> list[tuple[str, str]]:
    """[(pedido, respuesta final)] de los turnos ya terminados de la conversación."""
    turnos, pedido = [], None
    for m in state["messages"]:
        if _es_del_usuario(m):
            pedido = m.content
        elif isinstance(m, AIMessage) and m.name == "sintesis" and pedido is not None:
            turnos.append((pedido, m.content))
    return turnos  # el turno actual todavía no tiene síntesis, así que no entra


def contexto_conversacion(state: OrquestadorState) -> str:
    previos = turnos_anteriores(state)[-TURNOS_DE_CONTEXTO:]
    if not previos:
        return ""
    return "Conversación anterior:\n" + "\n\n".join(
        f"Usuario: {p}\nRespuesta: {r[:700]}" for p, r in previos
    ) + "\n\n"


def aportes_del_turno(state: OrquestadorState) -> list[Aporte]:
    turno = turno_actual(state)
    return [a for a in state.get("aportes", []) if a.get("turno") == turno]


def resumen_de_aportes(aportes: list[Aporte]) -> str:
    if not aportes:
        return "(todavía no hay aportes)"
    return "\n\n".join(
        f"Aporte {i} — {a['agente']}\n- instrucción: {a['instruccion']}\n- herramientas: {', '.join(a['herramientas']) or 'ninguna'}"
        f"\n- resultado:\n{a['resultado']}"
        + "".join(f"\n⚠ ADVERTENCIA (validación automática): {adv}" for adv in a.get("advertencias", []))
        for i, a in enumerate(aportes, 1)
    )


def construir_grafo(
    modelo: BaseChatModel,
    checkpointer: BaseCheckpointSaver | None,
    enviar: Enviador,
    recuperador: RecuperadorHibrido,
) -> CompiledStateGraph:
    decidir = modelo.with_structured_output(DecisionSupervisor)  # el Literal obliga a elegir un nodo válido
    especialistas = {"investigador": crear_investigador(modelo, recuperador), "analista": crear_analista(modelo)}

    async def supervisor(state: OrquestadorState) -> dict[str, Any]:
        pasos = state.get("pasos", 0) + 1
        if pasos > MAX_PASOS:
            # condición de parada dura: si no terminó en MAX_PASOS, cierro con lo que haya
            aviso = f"Llegué al límite de {MAX_PASOS} pasos: cierro con la información que hay."
            return {"next_agent": "FINALIZAR", "instruccion": "", "pasos": pasos,
                    "messages": [AIMessage(aviso, name="supervisor")]}

        consulta = (
            f"{contexto_conversacion(state)}Pedido actual del usuario:\n{pedido_del_usuario(state)}\n\n"
            f"Aportes de este pedido (paso {pasos} de {MAX_PASOS}):\n{resumen_de_aportes(aportes_del_turno(state))}"
        )
        decision = await decidir.ainvoke([SystemMessage(SUPERVISOR_PROMPT), HumanMessage(consulta)])
        texto = f"{decision.evaluacion}\n→ {decision.siguiente}" + (f": {decision.instruccion}" if decision.instruccion else "")
        return {
            "next_agent": decision.siguiente,
            "instruccion": decision.instruccion,
            "pasos": pasos,
            "messages": [AIMessage(texto, name="supervisor")],
        }

    def nodo_especialista(nombre: str):
        agente = especialistas[nombre]

        async def nodo(state: OrquestadorState) -> dict[str, Any]:
            # contexto mínimo: el especialista recibe la instrucción, no toda la conversación.
            # El analista además recibe lo que trajo el investigador en este pedido (los datos que tiene que procesar).
            texto = state["instruccion"]
            if nombre == "analista":
                datos = [a["resultado"] for a in aportes_del_turno(state) if a["agente"] == "investigador"]
                texto += "\n\nDatos del investigador:\n" + ("\n---\n".join(datos) or "(no hay datos todavía)")

            salida = await agente.ainvoke({"messages": [HumanMessage(texto)]})
            resultado = salida["messages"][-1].content
            herramientas = [
                f"{tc['name']}({', '.join(f'{k}={v!r}' for k, v in tc['args'].items())})"
                for m in salida["messages"] if isinstance(m, AIMessage) for tc in m.tool_calls
            ]
            advertencias = []
            if nombre == "analista":
                # validación determinística: ¿cada número de sus cuentas tiene origen?
                expresiones = [tc["args"].get("expresion", "") for m in salida["messages"] if isinstance(m, AIMessage)
                               for tc in m.tool_calls if tc["name"] == "calcular"]
                previos = resultados_de_calculos([m.content for m in salida["messages"] if isinstance(m, ToolMessage)])
                inventados = numeros_sin_origen(expresiones, texto, previos)
                if inventados:
                    advertencias.append(
                        "El analista usó números que no aparecen en los datos del investigador ni en la instrucción: "
                        + ", ".join(f"{n:g}" for n in inventados))
            aporte: Aporte = {"agente": nombre, "instruccion": state["instruccion"], "resultado": resultado,
                              "herramientas": herramientas, "turno": turno_actual(state), "advertencias": advertencias}
            return {"aportes": [aporte], "messages": [AIMessage(resultado, name=nombre)]}

        return nodo

    async def sintesis(state: OrquestadorState) -> dict[str, Any]:
        consulta = (
            f"{contexto_conversacion(state)}Pedido actual del usuario:\n{pedido_del_usuario(state)}\n\n"
            f"Aportes:\n{resumen_de_aportes(aportes_del_turno(state))}"
        )
        respuesta = await modelo.ainvoke([SystemMessage(SINTESIS_PROMPT), HumanMessage(consulta)])
        return {"messages": [AIMessage(respuesta.content, name="sintesis")], "task_completed": True}

    def ruta_supervisor(state: OrquestadorState) -> Literal["investigador", "analista", "sintesis"]:
        return "sintesis" if state["next_agent"] == "FINALIZAR" else state["next_agent"]

    grafo = StateGraph(OrquestadorState)
    grafo.add_node("supervisor", supervisor)
    grafo.add_node("investigador", nodo_especialista("investigador"))
    grafo.add_node("analista", nodo_especialista("analista"))
    grafo.add_node("sintesis", sintesis)
    grafo.add_node("aprobacion_humana", crear_nodo_aprobacion(enviar))

    grafo.add_edge(START, "supervisor")
    grafo.add_conditional_edges("supervisor", ruta_supervisor)  # los destinos salen del Literal del return
    grafo.add_edge("investigador", "supervisor")
    grafo.add_edge("analista", "supervisor")
    # después de la síntesis: si la tarea es crítica (hay que mandar el informe afuera) se frena a esperar aprobación
    grafo.add_conditional_edges("sintesis", ruta_post_sintesis, {"aprobacion_humana": "aprobacion_humana", END: END})
    grafo.add_edge("aprobacion_humana", END)

    # con checkpointer, cada paso queda guardado por thread_id (la conversación): sobrevive a un reinicio
    return grafo.compile(checkpointer=checkpointer)


def entrada_del_turno(pedido: str, enviar_a: str | None = None) -> dict[str, Any]:
    """Lo que entra al grafo en cada turno. Los aportes y mensajes anteriores siguen en el checkpoint (se suman)."""
    return {"messages": [HumanMessage(pedido)], "pasos": 0, "next_agent": "", "instruccion": "",
            "task_completed": False, "enviar_a": enviar_a, "envio": None}


def config_de_conversacion(conversation_id: str, job_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": conversation_id}, "recursion_limit": RECURSION_LIMIT,
            "metadata": {"job_id": job_id, "conversation_id": conversation_id}, "run_name": "orquestador"}
