import io
import zipfile

from app.models import Insight, Reel, Topic, TopicSynthesis, UserNote


def test_export_zip_has_item_and_topic_notes(authed, db_session, owner_vault):
    t = Topic(name="Behavioral Economics"); db_session.add(t); db_session.flush()
    db_session.add(TopicSynthesis(topic_id=t.id, vault_id=owner_vault, markdown="- Losses loom larger [1]"))
    r = Reel(source_key="EX", url="https://x/y", kind="web", status="ready", title="Loss Aversion: why: it/hurts",
             summary="Losses hurt.", tags=["kahneman"], transcript_original="hello there")
    r.user_notes = [UserNote(note="for my pricing page")]
    r.insights = [Insight(position=0, text="Losses ~2x gains", importance="core")]
    r.topics = [t]; db_session.add(r); db_session.flush()
    res = authed.get("/api/export.zip")
    assert res.status_code == 200 and res.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(res.content))
    names = z.namelist()
    item = next(n for n in names if n.startswith("Items/"))
    assert "/" not in item[len("Items/"):] and ":" not in item
    body = z.read(item).decode()
    assert body.startswith("---\n") and "source: https://x/y" in body and "[[Behavioral Economics]]" in body
    assert "- Losses ~2x gains" in body and "for my pricing page" in body and "hello there" in body
    topic = z.read("Topics/Behavioral Economics.md").decode()
    assert "Losses loom larger" in topic and "[[" in topic


def test_export_keeps_pending_saves_uploads_and_collections(authed, db_session):
    """Audit: the zip held only "ready" items — failed/queued links and the owner's uploads were lost."""
    from pathlib import Path

    from app.config import get_settings
    from app.models import Collection, ReelCollection
    from app.storage import Storage

    st = Storage(get_settings().data_dir)
    failed = Reel(source_key="EXF", url="https://example.com/broken", kind="web", status="failed",
                  error="That website couldn't be found — check the link.")
    failed.user_notes = [UserNote(note="read later")]
    queued = Reel(source_key="EXQ", url="https://youtu.be/abc", kind="youtube", status="queued")
    shot = Reel(source_key="img:EX", kind="image", status="ready", title="Stop writing prompts. Write briefs.",
                summary="s")
    db_session.add_all([failed, queued, shot]); db_session.flush()
    img = st.reel_dir(shot.id) / "upload.png"
    img.write_bytes(b"\x89PNG fake bytes")
    shot.images = [st.relative(img)]
    col = Collection(name="Export shelf"); db_session.add(col); db_session.flush()
    db_session.add(ReelCollection(reel_id=shot.id, collection_id=col.id, source="user")); db_session.flush()
    db_session.expire(shot)

    z = zipfile.ZipFile(io.BytesIO(authed.get("/api/export.zip").content))
    names = z.namelist()
    pending = z.read("Pending.md").decode()
    assert "https://example.com/broken" in pending and "couldn't be found" in pending and "read later" in pending
    assert "https://youtu.be/abc" in pending and "queued" in pending
    note = "Items/Stop writing prompts. Write briefs.md"  # no "..md"
    assert note in names
    body = z.read(note).decode()
    assert 'collections: ["Export shelf"]' in body
    media = [n for n in names if n.startswith("Media/")]
    assert media == ["Media/Stop writing prompts. Write briefs/01.png"] and f"![[{media[0]}]]" in body
    assert z.read(media[0]) == b"\x89PNG fake bytes"
    Path(img).unlink()


def test_safe_name_strips_trailing_dots():
    from app.api.export import safe_name
    assert safe_name("Write briefs.") == "Write briefs" and safe_name("...") == "Untitled"
