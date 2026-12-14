"""Lee la base de conocimiento (data/conocimiento/*.md) y la parte en fragmentos con su metadata.

Cada documento arranca con un encabezado `---` con id, título, tipo, año, área y fecha. Los fragmentos se cortan por
sección (`## ...`) y cada uno lleva adelante el título del documento y de la sección: así un fragmento suelto como
"Q1 1480, Q2 1620..." sigue diciendo de qué producto y de qué año habla (mejora tanto el BM25 como el embedding).
"""

import re
from pathlib import Path

from pydantic import BaseModel, Field

MAX_CARACTERES = 700  # si una sección es más larga, se corta por párrafos


class Fragmento(BaseModel):
    id: str = Field(description="id único del fragmento: <doc_id>-c<n>")
    doc_id: str
    titulo: str
    tipo: str
    anio: int
    area: str
    fecha: str
    chunk: int
    texto: str

    def metadata(self) -> dict:
        return self.model_dump(exclude={"id"})


def leer_documento(ruta: Path) -> tuple[dict, str]:
    contenido = ruta.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", contenido, re.S)
    if not m:
        raise ValueError(f"{ruta.name}: falta el encabezado con la metadata (--- ... ---)")
    meta = dict(linea.split(": ", 1) for linea in m.group(1).splitlines() if linea.strip())
    for campo in ("id", "titulo", "tipo", "anio", "area", "fecha"):
        if campo not in meta:
            raise ValueError(f"{ruta.name}: falta '{campo}' en la metadata")
    return meta, m.group(2).strip()


def _secciones(cuerpo: str) -> list[tuple[str, str]]:
    """[(nombre de la sección, texto)]. Lo que está antes del primer ## va como sección "General"."""
    partes = re.split(r"^## +(.+)$", cuerpo, flags=re.M)
    secciones = [("General", re.sub(r"^# .+\n", "", partes[0]).strip())]
    secciones += [(partes[i].strip(), partes[i + 1].strip()) for i in range(1, len(partes), 2)]
    return [(nombre, texto) for nombre, texto in secciones if texto]


def _partir(texto: str) -> list[str]:
    if len(texto) <= MAX_CARACTERES:
        return [texto]
    trozos, actual = [], ""
    for parrafo in texto.split("\n"):
        if actual and len(actual) + len(parrafo) > MAX_CARACTERES:
            trozos.append(actual.strip())
            actual = ""
        actual += parrafo + "\n"
    return trozos + ([actual.strip()] if actual.strip() else [])


def fragmentar(ruta: Path) -> list[Fragmento]:
    meta, cuerpo = leer_documento(ruta)
    fragmentos = []
    for seccion, texto in _secciones(cuerpo):
        for trozo in _partir(texto):
            n = len(fragmentos)
            fragmentos.append(
                Fragmento(
                    id=f"{meta['id']}-c{n}", doc_id=meta["id"], titulo=meta["titulo"], tipo=meta["tipo"],
                    anio=int(meta["anio"]), area=meta["area"], fecha=meta["fecha"], chunk=n,
                    texto=f"{meta['titulo']} — {seccion}\n{trozo}",
                )
            )
    return fragmentos


def cargar_corpus(carpeta: Path) -> list[Fragmento]:
    rutas = sorted(carpeta.glob("*.md"))
    if not rutas:
        raise FileNotFoundError(f"No hay documentos .md en {carpeta}")
    return [f for ruta in rutas for f in fragmentar(ruta)]
