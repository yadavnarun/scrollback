"""Recall cards as an Anki text import (GET /api/review/anki.txt, app.api.review.anki_notes)."""
from datetime import datetime, timezone

from app.models import Insight, Reel, ReviewCard, Topic


def _card(db_session, owner_id, vault_id, *, key="https://example.org/a", question="What\tdoes it\nsay? It's &",
          answer='"It <says> this." — someone', at_s=83.0, suspended=False, topics=("Video Editing",)):
    r = Reel(kind="web", source_key=key, url=key, title="Cuts & pacing", status="ready")
    for name in topics:
        r.topics.append(db_session.query(Topic).filter_by(name=name).one_or_none() or Topic(name=name))
    ins = Insight(position=0, text="Point", importance="core", kind="fact", question=question, answer=answer, at_s=at_s)
    r.insights.append(ins)
    db_session.add(r)
    db_session.flush()
    db_session.add(ReviewCard(user_id=owner_id, insight_id=ins.id, due_at=datetime.now(timezone.utc), suspended=suspended))
    db_session.flush()
    return r, ins


def _notes(text):
    return [line.split("\t") for line in text.splitlines() if not line.startswith("#")]


def test_cards_export_as_anki_notes_with_stable_ids(authed, db_session, owner_id, owner_vault):
    r, ins = _card(db_session, owner_id, owner_vault)
    _card(db_session, owner_id, owner_vault, key="https://example.org/b", suspended=True)  # taken out of Recall

    res = authed.get("/api/review/anki.txt")
    assert res.status_code == 200
    assert "attachment" in res.headers["content-disposition"] and res.headers["content-type"].startswith("text/plain")
    head = [line for line in res.text.splitlines() if line.startswith("#")]
    assert "#guid column:1" in head and "#html:true" in head and "#deck:Scrollback" in head

    [(guid, front, back, tags)] = _notes(res.text)
    assert guid == f"sb-{ins.id}"
    assert front == "What does it<br>say? It's &amp;"  # a tab or newline would break the row
    assert back.startswith("&quot;It &lt;says&gt; this.&quot; — someone<br><br>")
    assert f'/reels/{r.id}">Cuts &amp; pacing</a> · 1:23' in back and 'href="https://example.org/a">source' in back
    assert tags.split() == ["scrollback", "scrollback::Video_Editing"]
    assert authed.get("/api/review/anki.txt").text == res.text  # same ids again: Anki updates instead of copying


def test_the_sample_library_stays_out(authed, db_session, owner_id, owner_vault):
    from app.sample import SAMPLE_PREFIX

    _card(db_session, owner_id, owner_vault, key=f"{SAMPLE_PREFIX}{owner_vault}:1")
    assert _notes(authed.get("/api/review/anki.txt").text) == []
