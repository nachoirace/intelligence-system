"""RAG: corpus y metadata, ingesta idempotente, búsqueda léxica, filtros, fusión RRF y la herramienta del investigador."""

import pytest
from pydantic import ValidationError

from app.agents import crear_herramienta_busqueda
from app.agents.research_agent import BuscarConocimientoInput, ResultadoBusqueda
from app.config import OBLIGATORIAS, cargar_config
from app.rag.corpus import fragmentar, leer_documento
from app.rag.ingesta import asegurar_indice, ingestar
from app.rag.recuperador import K_RRF, PESO_DENSO, PESO_LEXICO, RecuperadorHibrido, tokenizar
from tests.conftest import CARPETA, IndiceEnMemoria


def test_corpus_con_metadata_completa(fragmentos):
    assert len({f.doc_id for f in fragmentos}) == 11
    assert len({f.id for f in fragmentos}) == len(fragmentos)  # ids únicos y fijos (<doc_id>-c<n>)
    for f in fragmentos:
        assert f.tipo in {"ventas", "resenas", "postventa", "marketing", "mercado", "producto", "politica"}
        assert 2024 <= f.anio <= 2025 and f.texto.startswith(f.titulo)  # cada fragmento lleva su título adelante
        assert len(f.texto) <= 800


def test_los_fragmentos_se_cortan_por_seccion():
    partes = fragmentar(CARPETA / "ventas-2025.md")
    assert [p.id for p in partes] == ["VENT-2025-c0", "VENT-2025-c1", "VENT-2025-c2", "VENT-2025-c3"]
    assert "Quiebre de stock" in partes[1].texto and "300 unidades" in partes[1].texto


def test_documento_sin_metadata_falla(tmp_path):
    (tmp_path / "x.md").write_text("# sin encabezado", encoding="utf-8")
    with pytest.raises(ValueError):
        leer_documento(tmp_path / "x.md")


def test_tokenizar_saca_tildes_y_mayusculas():
    assert tokenizar("Reseñas DEVOLUCIÓN 2025") == ["resenas", "devolucion", "2025"]


async def test_ingesta_idempotente_y_solo_si_falta(fragmentos):
    from langchain_core.embeddings import DeterministicFakeEmbedding

    indice, emb = IndiceEnMemoria(), DeterministicFakeEmbedding(size=8)
    cfg = type("C", (), {"pinecone_namespace": "test"})()
    assert await asegurar_indice(cfg, indice, emb, fragmentos) == len(fragmentos)
    await ingestar(fragmentos, indice, emb)  # volver a correrla pisa los mismos ids
    assert await indice.contar() == len(fragmentos)
    assert indice.vectores["VENT-2025-c0"][1]["anio"] == 2025  # la metadata viaja con el vector


async def test_busqueda_lexica_encuentra_palabras_exactas(recuperador):
    assert recuperador.buscar_lexica("Nimbus Pro Eclipse")[0] == "COMP-2025-c1"
    assert recuperador.buscar_lexica("costo promedio de cada reemplazo")[0] == "POL-GARANTIA-c0"


async def test_los_filtros_se_aplican_en_las_dos_busquedas(recuperador):
    resultado = await recuperador.buscar("devoluciones motivos", k=4, tipo="postventa", anio=2024)
    assert resultado and all(f.tipo == "postventa" and f.anio == 2024 for f in resultado)
    assert recuperador.indice.consultas[-1]["filtro"] == {"tipo": {"$eq": "postventa"}, "anio": {"$eq": 2024}}


async def test_fusion_rrf():
    class IndiceFijo:
        async def consultar(self, vector, k, filtro):
            return [("B", 0.9), ("A", 0.8)]

    class Emb:
        async def aembed_query(self, texto):
            return [0.0]

    from app.rag.corpus import Fragmento

    base = dict(titulo="t", tipo="ventas", anio=2025, area="x", fecha="2025-01-01", chunk=0)
    fragmentos = [Fragmento(id="A", doc_id="A", texto="ventas aura", **base),
                  Fragmento(id="B", doc_id="B", texto="otra cosa", **base),
                  Fragmento(id="C", doc_id="C", texto="nada que ver", **base)]  # con 3 docs el IDF de BM25 es > 0
    rec = RecuperadorHibrido(fragmentos, IndiceFijo(), Emb())
    r = await rec.buscar("ventas aura", k=2)
    # A: 2do en la vectorial + 1ro en la léxica; B: 1ro en la vectorial y no aparece en la léxica
    assert [f.id for f in r] == ["A", "B"]
    assert r[0].puntaje_rrf == pytest.approx(round(PESO_DENSO / (K_RRF + 2) + PESO_LEXICO / (K_RRF + 1), 5))
    assert r[0].encontrado_por == ["vectorial", "lexica"] and r[1].encontrado_por == ["vectorial"]


async def test_herramienta_del_investigador_valida_entrada_y_salida(recuperador):
    herramienta = crear_herramienta_busqueda(recuperador)
    salida = await herramienta.ainvoke({"consulta": "unidades vendidas", "tipo": "ventas", "anio": 2025, "k": 2})
    r = ResultadoBusqueda.model_validate(salida)
    assert r.mensaje == "ok" and r.filtros == {"tipo": "ventas", "anio": 2025}
    assert all(f.doc_id == "VENT-2025" for f in r.fragmentos)
    with pytest.raises(ValidationError):
        BuscarConocimientoInput(consulta="ventas", tipo="inventado")
    with pytest.raises(ValidationError):
        BuscarConocimientoInput(consulta="ventas", k=50)


async def test_sin_resultados(recuperador):
    salida = await crear_herramienta_busqueda(recuperador).ainvoke({"consulta": "ventas", "tipo": "ventas", "anio": 2023})
    assert salida["mensaje"] == "sin resultados" and salida["fragmentos"] == []


def test_config_pide_las_variables_obligatorias(monkeypatch):
    for v in OBLIGATORIAS:
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(RuntimeError, match="PINECONE_INDEX_NAME"):
        cargar_config()


# --- Validación determinística de los números del analista ---------------------------------------------------------

from app.validacion import numeros, numeros_sin_origen, resultados_de_calculos  # noqa: E402


def test_numeros_entiende_los_formatos():
    assert numeros("7100 unidades, 7.100, 45.000 pesos, 14,52%, 0.41 y 319.500.000") == {
        7100.0, 45000.0, 14.52, 0.41, 319500000.0}


def test_detecta_numeros_inventados():
    datos = "Q4 2610 unidades [VENT-2025]. Motivos: bluetooth 41%."
    assert numeros_sin_origen(["2610 * 15000"], datos, []) == [15000.0]        # el precio no estaba en los datos
    assert numeros_sin_origen(["284 * 0.41"], "284 devoluciones, 41%", []) == []  # 41% → 0.41 es válido
    assert numeros_sin_origen(["5964000 - 4158000"], "", [5964000.0, 4158000.0]) == []  # encadena resultados previos
    assert numeros_sin_origen(["(7100 - 6200) / 6200 * 100"], "6200 y 7100", []) == []


def test_resultados_de_calculos():
    assert resultados_de_calculos(['{"expresion": "1+1", "resultado": 2.0}', "texto", '{"error": "x"}']) == [2.0]
