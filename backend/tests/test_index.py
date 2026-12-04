from sqlalchemy import select

from app.models import Chunk, Insight, Reel
from app.pipeline.index import chunk_text, index_step
from tests.fakes import FakeEmbedder


def test_chunk_short_text_single():
    assert chunk_text("Hello there.") == ["Hello there."]


def test_chunk_long_text_splits_on_sentences_with_limit():
    text = " ".join(f"Sentence number {i} is here." for i in range(100))
    chunks = chunk_text(text, max_chars=200, overlap=40)
    assert len(chunks) > 5 and all(len(c) <= 200 for c in chunks)
    assert all(c.endswith(".") for c in chunks)


def test_chunk_empty():
    assert chunk_text("   ") == []


def test_index_creates_chunks_by_kind(db_session):
    from app.models import UserNote

    r = Reel(source_key="I1", url="u", title="T", summary="S", caption="cap", screen_text="scr",
             transcript_original="नमस्ते दुनिया", transcript_en="hello world", transcript_lang="hi")
    r.user_notes = [UserNote(note="my note")]
    r.insights = [Insight(position=0, text="ins one"), Insight(position=1, text="ins two")]
    db_session.add(r); db_session.flush()
    index_step(db_session, r, FakeEmbedder())
    index_step(db_session, r, FakeEmbedder())  # idempotent
    chunks = db_session.scalars(select(Chunk).where(Chunk.reel_id == r.id)).all()
    kinds = sorted(c.kind for c in chunks)
    assert kinds == sorted(["summary", "insight", "insight", "note", "caption", "screen", "transcript", "transcript"])
    note = next(c for c in chunks if c.kind == "note")
    assert note.user_id is not None and note.vault_id is None  # private to its writer
    assert all(c.user_id is None and c.vault_id is None for c in chunks if c.kind != "note")
    from app.models import EMBED_DIM
    assert all(c.embedding is not None and len(c.embedding) == EMBED_DIM for c in chunks)
    assert any(c.text.startswith("T") and "S" in c.text for c in chunks if c.kind == "summary")


def test_index_skips_empty_and_duplicate_english(db_session):
    r = Reel(source_key="I2", url="u", title="T", summary="S", transcript_original="hi", transcript_en="hi",
             transcript_lang="en")
    db_session.add(r); db_session.flush()
    index_step(db_session, r, FakeEmbedder())
    kinds = sorted(c.kind for c in db_session.scalars(select(Chunk).where(Chunk.reel_id == r.id)))
    assert kinds == ["summary", "transcript"]


import pytest  # noqa: E402


@pytest.mark.slow
def test_real_multilingual_embedder():
    from app.config import get_settings
    from app.pipeline.index import FastEmbedder

    e = FastEmbedder(get_settings().embed_model)
    en, hi, other = e.embed(["fear of losing money", "पैसे खोने का डर", "recipe for chocolate cake"])
    dot = lambda a, b: sum(x * y for x, y in zip(a, b)) / (sum(x * x for x in a) ** .5 * sum(y * y for y in b) ** .5)
    from app.models import EMBED_DIM
    assert len(en) == EMBED_DIM
    assert dot(en, hi) > dot(en, other)
