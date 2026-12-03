from app.models import Conversation, Message, Reel
from app.pipeline.steps import process_reel
from tests.fakes import make_deps


def _convo(db):
    c = Conversation(title="q"); db.add(c); db.flush()
    db.add(Message(conversation_id=c.id, role="user", content="What do I know about hooks?"))
    a = Message(conversation_id=c.id, role="assistant", content="- Open with the payoff [1]",
                citations=[{"n": 1, "reel_id": 99, "title": "3-second hook"}])
    db.add(a); db.flush()
    return a


def test_save_answer_creates_note_item(authed, db_session):
    a = _convo(db_session)
    r = authed.post(f"/api/messages/{a.id}/save")
    assert r.status_code == 201
    item = db_session.get(Reel, r.json()["id"])
    assert item.kind == "note" and item.source_title == "What do I know about hooks?"
    assert "Open with the payoff" in item.body_text and "3-second hook" in item.body_text
    assert item.raw_meta["citations"][0]["reel_id"] == 99
    again = authed.post(f"/api/messages/{a.id}/save")
    assert again.status_code == 200 and again.json()["duplicate"] is True


def test_only_assistant_messages_can_be_saved(authed, db_session):
    a = _convo(db_session)
    q = db_session.query(Message).filter_by(conversation_id=a.conversation_id, role="user").one()
    assert authed.post(f"/api/messages/{q.id}/save").status_code == 422
    assert authed.post("/api/messages/999999/save").status_code == 404


def test_note_item_processes(db_session, tmp_path):
    r = Reel(kind="note", source_key="note:msg:1", status="queued", current_step="fetch", source_title="Q",
             body_text="Open with the payoff."); db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path)
    process_reel(db_session, r.id, deps)
    assert r.status == "ready" and deps.analyzer.last_kwargs["kind"] == "note"
