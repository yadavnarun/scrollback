"""Process-wide singletons for the API (models load once)."""
from functools import lru_cache

from app.pipeline.index import CrossEncoderReranker, FastEmbedder
from app.search_models import embed_model, rerank_model


@lru_cache
def get_embedder() -> FastEmbedder:
    return FastEmbedder(embed_model())


@lru_cache
def get_translator():
    from app.search_query import LLMTranslator

    return LLMTranslator()


@lru_cache
def get_reranker() -> CrossEncoderReranker:
    return CrossEncoderReranker(rerank_model())
