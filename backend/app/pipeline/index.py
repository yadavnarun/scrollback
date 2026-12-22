from pathlib import Path
import re
from threading import Lock
from typing import Literal, Protocol

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import Chunk, Reel


class Embedder(Protocol):
    def embed(self, texts: list[str], kind: Literal["query", "passage"] = "passage") -> list[list[float]]: ...


def _model_cache() -> str:
    """Keep downloaded models out of $TMPDIR (macOS clears it), under data/models."""
    from app.config import get_settings

    d = Path(get_settings().model_cache_dir).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


# Embedding models fastembed doesn't list itself: the multilingual e5 family's ONNX exports on Hugging Face (Xenova's,
# which ship int8-quantised weights next to the full ones). name -> (repo, model file, dimensions, download GB).
# scripts/eval_retrieval.py measures them against each other.
EXTRA_EMBEDDERS = {
    "intfloat/multilingual-e5-large-int8": ("Xenova/multilingual-e5-large", "onnx/model_quantized.onnx", 1024, 0.56),
    "intfloat/multilingual-e5-base": ("Xenova/multilingual-e5-base", "onnx/model.onnx", 768, 1.11),
    "intfloat/multilingual-e5-base-int8": ("Xenova/multilingual-e5-base", "onnx/model_quantized.onnx", 768, 0.28),
    "intfloat/multilingual-e5-small": ("Xenova/multilingual-e5-small", "onnx/model.onnx", 384, 0.47),
    "intfloat/multilingual-e5-small-int8": ("Xenova/multilingual-e5-small", "onnx/model_quantized.onnx", 384, 0.12),
}
_registered = False


def register_extra_models() -> None:
    """Teach fastembed the EXTRA_EMBEDDERS (mean pooling, normalised, as e5 is trained). Idempotent."""
    global _registered
    if _registered:
        return
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    known = {d["model"].lower() for d in TextEmbedding.list_supported_models()}
    for name, (repo, file, dim, size) in EXTRA_EMBEDDERS.items():
        if name.lower() not in known:
            TextEmbedding.add_custom_model(name, pooling=PoolingType.MEAN, normalization=True,
                                           sources=ModelSource(hf=repo), dim=dim, model_file=file, size_in_gb=size,
                                           license="mit")
    _registered = True


def embed_dim(model: str) -> int | None:
    """The model's vector size, from fastembed's model list (None for a model it doesn't know)."""
    from fastembed import TextEmbedding

    register_extra_models()
    return next((d["dim"] for d in TextEmbedding.list_supported_models() if d["model"].lower() == model.lower()), None)


class FastEmbedder:
    """Local multilingual sentence embeddings (fastembed / ONNX)."""

    _models: dict = {}
    _lock = Lock()

    def __init__(self, model: str):
        self.model = model

    def embed(self, texts, kind="passage"):
        from fastembed import TextEmbedding

        register_extra_models()
        if "e5" in self.model.lower():  # e5 models are trained with these prefixes
            texts = [f"{kind}: {t}" for t in texts]
        with self._lock:
            if self.model not in self._models:
                self._models[self.model] = TextEmbedding(self.model, cache_dir=_model_cache())
            return [list(map(float, v)) for v in self._models[self.model].embed(list(texts))]


class CrossEncoderReranker:
    """Scores (query, passage) relevance; used as a gate for meaning-only matches. Recent scores are remembered: the
    same search again, or with another filter, reads only what it hasn't read yet."""

    REMEMBER = 5000  # scores
    _models: dict = {}
    _lock = Lock()

    def __init__(self, model: str):
        self.model = model
        self._known: dict[tuple[str, str], float] = {}

    def score(self, query: str, texts: list[str]) -> list[float]:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        with self._lock:
            # Texts of similar length together, in small batches: every text in a batch costs as much as its longest.
            todo = sorted({t for t in texts if (query, t) not in self._known}, key=lambda t: (len(t), t))
            if todo:
                if self.model not in self._models:
                    self._models[self.model] = TextCrossEncoder(self.model, cache_dir=_model_cache())
                scores = list(map(float, self._models[self.model].rerank(query, todo, batch_size=8)))
                self._known.update(((query, t), sc) for t, sc in zip(todo, scores))
            out = [self._known[query, t] for t in texts]
            if len(self._known) > self.REMEMBER:
                self._known.clear()
            return out


def reindex_all_missing(session: Session, embedder: Embedder, batch: int = 25, on_batch=None) -> int:
    """Re-embed everything missing embeddings, in small batches (heartbeat between them)."""
    total = 0
    while (n := reindex_missing(session, embedder, batch)):
        total += n
        session.commit()
        if on_batch:
            on_batch()
    return total


def reindex_missing(session: Session, embedder: Embedder, limit: int = 200) -> int:
    """Re-embed ready items whose chunks have no embedding (e.g. after switching embedding models)."""
    from sqlalchemy import select

    ids = list(session.scalars(select(Chunk.reel_id).join(Reel, Reel.id == Chunk.reel_id)
                               .where(Chunk.embedding.is_(None), Reel.status == "ready").distinct().limit(limit)))
    for rid in ids:
        index_step(session, session.get(Reel, rid), embedder)
    session.flush()
    return len(ids)


_SENT = re.compile(r"(?<=[.!?।])\s+")


def chunk_text(text: str, max_chars: int = 800, overlap: int = 100) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    sentences, pieces = _SENT.split(text), []
    for s in sentences:  # hard-split sentences that are themselves too long
        while len(s) > max_chars:
            cut = s.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            pieces.append(s[:cut].strip())
            s = s[cut:].strip()
        if s:
            pieces.append(s)
    chunks, cur = [], []
    for p in pieces:
        if cur and len(" ".join(cur + [p])) > max_chars:
            chunks.append(" ".join(cur))
            tail: list[str] = []
            for q in reversed(cur):  # carry trailing sentences as overlap
                if len(" ".join([q] + tail)) > overlap:
                    break
                tail.insert(0, q)
            cur = tail if len(" ".join(tail + [p])) <= max_chars else []
        cur.append(p)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def index_step(session: Session, reel: Reel, embedder: Embedder) -> None:
    session.execute(delete(Chunk).where(Chunk.reel_id == reel.id))
    items: list[tuple[str, str]] = []
    head = "\n".join(x for x in (reel.title, reel.source_title if reel.source_title != reel.title else None,
                                  reel.summary) if x)
    feats = reel.features or {}
    craft = feats.get("craft") or {}
    labels = list(reel.tags or []) + list(feats.get("entities") or []) + list(craft.get("style_tags") or []) \
        + [t["name"] for t in craft.get("techniques") or [] if t.get("confidence") != "low"]
    if head and labels:
        head += "\n" + ", ".join(labels)
    if head:
        items.append(("summary", head))
    items += [("insight", i.text) for i in reel.insights if i.text.strip()]
    if craft.get("how_its_made"):
        how = [craft["how_its_made"]] + [f"{t['name']}: {t['how_to']}" for t in craft.get("techniques") or []
                                         if t.get("confidence") != "low"]
        items += [("craft", c) for c in chunk_text("\n".join(how))]
    for kind, text in (("caption", reel.caption), ("screen", reel.screen_text), ("body", reel.body_text)):
        items += [(kind, c) for c in chunk_text(text or "")]
    items += [("transcript", c) for c in chunk_text(reel.transcript_original or "")]
    from app.research import research_chunks  # Deeper: what the web says about the things this save mentions

    for text in research_chunks(reel):
        items += [("research", c) for c in chunk_text(text)]
    if reel.transcript_en and reel.transcript_en.strip() != (reel.transcript_original or "").strip():
        items += [("transcript", c) for c in chunk_text(reel.transcript_en)]
    owners: list[dict] = [{}] * len(items)  # shared chunks
    # Notes are private: each user's note is searchable only by them, a vault-wide note only in that vault.
    for n in sorted(reel.user_notes, key=lambda n: n.user_id):
        for c in chunk_text(n.note or ""):
            items.append(("note", c))
            owners.append({"user_id": n.user_id})
    for vi in sorted(reel.vault_items, key=lambda vi: vi.vault_id):
        for c in chunk_text(vi.note or ""):
            items.append(("note", c))
            owners.append({"vault_id": vi.vault_id})
    if items:
        vectors = embedder.embed([t for _, t in items], kind="passage")
        session.add_all(Chunk(reel_id=reel.id, kind=k, text=t, embedding=v, **o)
                        for (k, t), v, o in zip(items, vectors, owners))
    session.flush()
