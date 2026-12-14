"""Configuración del sistema: todo sale de variables de entorno (ver .env.example). Ni el modelo, ni el índice de
Pinecone, ni el namespace están escritos en el código."""

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

OBLIGATORIAS = (
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIMENSION",
    "PINECONE_API_KEY",
    "PINECONE_INDEX_NAME",
    "PINECONE_NAMESPACE",
)


@dataclass(frozen=True)
class Config:
    openai_model: str
    embedding_model: str
    embedding_dimension: int
    pinecone_api_key: str
    pinecone_index: str
    pinecone_namespace: str
    pinecone_cloud: str
    pinecone_region: str
    redis_url: str
    carpeta_conocimiento: Path
    ingestar_al_iniciar: bool


def cargar_config() -> Config:
    faltan = [v for v in OBLIGATORIAS if not os.getenv(v)]
    if faltan:
        raise RuntimeError(f"Faltan variables de entorno: {', '.join(faltan)}. Copiá .env.example a .env y completalas.")
    return Config(
        openai_model=os.environ["OPENAI_MODEL"],
        embedding_model=os.environ["EMBEDDING_MODEL"],
        embedding_dimension=int(os.environ["EMBEDDING_DIMENSION"]),
        pinecone_api_key=os.environ["PINECONE_API_KEY"],
        pinecone_index=os.environ["PINECONE_INDEX_NAME"],
        pinecone_namespace=os.environ["PINECONE_NAMESPACE"],
        pinecone_cloud=os.getenv("PINECONE_CLOUD", "aws"),
        pinecone_region=os.getenv("PINECONE_REGION", "us-east-1"),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379"),
        carpeta_conocimiento=Path(os.getenv("CARPETA_CONOCIMIENTO", RAIZ / "data" / "conocimiento")),
        ingestar_al_iniciar=os.getenv("INGESTAR_AL_INICIAR", "true").lower() == "true",
    )
