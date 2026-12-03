"""Process-wide singletons for the API (models load once)."""
from functools import lru_cache

from app.config import get_settings
from app.pipeline.index import CrossEncoderReranker, FastEmbedder


@lru_cache
def get_embedder() -> FastEmbedder:
    return FastEmbedder(get_settings().embed_model)


@lru_cache
def get_translator():
    from app.search_query import LLMTranslator

    return LLMTranslator()


@lru_cache
def get_reranker() -> CrossEncoderReranker:
    return CrossEncoderReranker(get_settings().rerank_model)
