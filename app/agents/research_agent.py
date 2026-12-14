"""Agente investigador: busca en la base de conocimiento con RAG híbrido (Pinecone + BM25). No calcula ni opina."""

from typing import Literal

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from app.rag.recuperador import FragmentoRecuperado, RecuperadorHibrido, TipoDocumento

INVESTIGADOR_PROMPT = """Sos el investigador del equipo. Tu único trabajo es buscar información en la base de \
conocimiento de la empresa con la herramienta buscar_conocimiento y devolver los datos encontrados.
- Si el pedido tiene varias partes (por ejemplo, cantidades y costos), buscá cada parte por separado: los datos \
pueden estar en documentos de distinto tipo (los costos de reemplazo y los plazos están en la política de garantía).
- Usá los filtros tipo y anio cuando el pedido los menciona: la búsqueda es más precisa. Si con filtros no \
encontrás un dato, volvé a buscarlo sin el filtro de tipo antes de decir que no está.
- La política de garantía y la ficha técnica valen para todos los años: no les pongas filtro de año.
- Podés buscar varias veces (por ejemplo, una vez por año).
- Devolvé los datos tal cual están en los fragmentos (números, fechas, textos de reseñas), indicando siempre el \
doc_id entre corchetes, por ejemplo [VENT-2025].
- No calcules, no interpretes y no des recomendaciones: eso lo hace otro agente.
- Si algo no está en la base, decilo explícitamente en vez de inventarlo."""


class BuscarConocimientoInput(BaseModel):
    consulta: str = Field(min_length=3, max_length=300, description="Qué buscar, en lenguaje natural.")
    tipo: TipoDocumento | None = Field(
        default=None,
        description="Filtra por tipo de documento: ventas, resenas, postventa (devoluciones), marketing, mercado "
        "(competencia), producto (ficha técnica) o politica (garantía).",
    )
    anio: int | None = Field(default=None, ge=2000, le=2100, description="Filtra por año del documento.")
    k: int = Field(default=4, ge=1, le=8, description="Cuántos fragmentos devolver.")


class ResultadoBusqueda(BaseModel):
    consulta: str
    filtros: dict[str, str | int]
    fragmentos: list[FragmentoRecuperado]
    mensaje: Literal["ok", "sin resultados"]


def crear_herramienta_busqueda(recuperador: RecuperadorHibrido) -> BaseTool:
    @tool(args_schema=BuscarConocimientoInput)
    async def buscar_conocimiento(consulta: str, tipo: str | None = None, anio: int | None = None, k: int = 4) -> dict:
        """Busca en la base de conocimiento interna de la empresa (informes de ventas 2024 y 2025, reseñas de clientes, devoluciones, inversión en marketing, competencia, ficha técnica y política de garantía de los Auriculares Aura X) con búsqueda híbrida (semántica + palabras exactas). Devuelve los fragmentos más relevantes con su doc_id, tipo, año y texto. Usá los filtros tipo y anio cuando el pedido los mencione. Si no encuentra nada, devuelve "sin resultados": probá con otras palabras o sin filtros."""
        fragmentos = await recuperador.buscar(consulta, k=k, tipo=tipo, anio=anio)
        filtros = {k_: v for k_, v in (("tipo", tipo), ("anio", anio)) if v is not None}
        return ResultadoBusqueda(
            consulta=consulta, filtros=filtros, fragmentos=fragmentos,
            mensaje="ok" if fragmentos else "sin resultados",
        ).model_dump()

    return buscar_conocimiento


def crear_investigador(modelo: BaseChatModel, recuperador: RecuperadorHibrido):
    # create_agent es el reemplazo de create_react_agent en LangGraph 1.x (arma el mismo ciclo ReAct)
    return create_agent(
        modelo, [crear_herramienta_busqueda(recuperador)], system_prompt=INVESTIGADOR_PROMPT, name="investigador"
    )
