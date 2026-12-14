"""Crea los clientes que usan los agentes (LLM y embeddings) a partir de la configuración."""

from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.config import Config


def crear_modelo(cfg: Config) -> BaseChatModel:
    return ChatOpenAI(model=cfg.openai_model, temperature=0)


def crear_embeddings(cfg: Config) -> OpenAIEmbeddings:
    # los fragmentos son cortos (< 700 caracteres): no hace falta que LangChain los parta por tokens con tiktoken
    # (además así no se descarga el tokenizador al arrancar)
    return OpenAIEmbeddings(
        model=cfg.embedding_model, dimensions=cfg.embedding_dimension, check_embedding_ctx_length=False
    )
