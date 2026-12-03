from app.ask import EMPTY_ANSWER, AskDeps, ask_events
from app.models import Conversation, Insight, Message, Reel
from app.pipeline.index import index_step
from tests.fakes import FakeEmbedder


class FakePlanner:
    def __init__(self):
        self.calls = []

    def plan(self, question, history):
        self.calls.append((question, history))
        return [question]


class FakeAnswerer:
    def __init__(self):
        self.calls = []

    def stream_answer(self, question, history, sources):
        self.calls.append((question, history, sources))
        yield "Losses hurt more "
        yield "[1]."


def _deps():
    return AskDeps(embedder=FakeEmbedder(), planner=FakePlanner(), answerer=FakeAnswerer())


def _events(session, deps, question, conversation_id=None):
    return list(ask_events(session, deps, conversation_id, question))


def test_empty_library_returns_fixed_text_without_claude(db_session):
    deps = _deps()
    ev = _events(db_session, deps, "what about loss aversion?")
    kinds = [k for k, _ in ev]
    assert kinds[0] == "status" and "meta" in kinds and kinds[-1] == "done"
    assert "".join(d for k, d in ev if k == "token") == EMPTY_ANSWER
    assert deps.answerer.calls == []
    meta = next(d for k, d in ev if k == "meta")
    assert meta["sources"] == []
    msgs = db_session.query(Message).filter_by(conversation_id=meta["conversation_id"]).all()
    assert [m.role for m in msgs] == ["user", "assistant"] and msgs[1].citations == []


def test_answer_with_sources_streams_and_persists(db_session):
    deps = _deps()
    r = Reel(source_key="Q1", url="u", status="ready", title="Loss aversion", summary="loss aversion pricing")
    r.insights = [Insight(position=0, text="loss aversion is about 2x")]
    db_session.add(r); db_session.flush()
    index_step(db_session, r, deps.embedder)
    ev = _events(db_session, deps, "loss aversion")
    meta = next(d for k, d in ev if k == "meta")
    assert meta["sources"] == [{"n": 1, "reel_id": r.id, "title": "Loss aversion", "creator_handle": None,
                                "thumb_url": None, "kind": "instagram"}]
    assert "".join(d for k, d in ev if k == "token") == "Losses hurt more [1]."
    q, history, sources = deps.answerer.calls[0]
    assert q == "loss aversion" and history == [] and "2x" in sources[0].text
    convo = db_session.get(Conversation, meta["conversation_id"])
    assert convo.title == "loss aversion"
    assert convo.messages[-1].content == "Losses hurt more [1]." and convo.messages[-1].citations[0]["reel_id"] == r.id


def test_follow_up_passes_history(db_session):
    deps = _deps()
    first = next(d for k, d in _events(db_session, deps, "first question") if k == "meta")
    _events(db_session, deps, "and then?", first["conversation_id"])
    q, history = deps.planner.calls[-1]
    assert q == "and then?" and [m["role"] for m in history] == ["user", "assistant"]


def test_answerer_error_becomes_error_event(db_session):
    class Boom(FakeAnswerer):
        def stream_answer(self, *a):
            yield "partial"
            raise RuntimeError("usage limit")

    deps = AskDeps(embedder=FakeEmbedder(), planner=FakePlanner(), answerer=Boom())
    r = Reel(source_key="Q2", url="u", status="ready", title="x", summary="topic words")
    db_session.add(r); db_session.flush()
    index_step(db_session, r, deps.embedder)
    ev = _events(db_session, deps, "topic words")
    assert ev[-1][0] == "error" and ev[-1][1]["message"] == "Couldn't finish the answer. Try asking again."


def test_provider_error_in_ask_is_plain_words(db_session):
    from app.ai.base import ProviderError

    class Limited(FakeAnswerer):
        def stream_answer(self, *a):
            raise ProviderError("claude-cli: rate or usage limit reached (stderr: 429 …)", kind="rate_limited")
            yield ""

    deps = AskDeps(embedder=FakeEmbedder(), planner=FakePlanner(), answerer=Limited())
    r = Reel(source_key="Q3", url="u", status="ready", title="x", summary="topic words")
    db_session.add(r); db_session.flush()
    index_step(db_session, r, deps.embedder)
    msg = _events(db_session, deps, "topic words")[-1][1]["message"]
    assert "usage limit was reached" in msg and "stderr" not in msg and "claude-cli" not in msg


def test_ask_api_sse(authed, db_session, monkeypatch):
    from app.api import ask as ask_api

    monkeypatch.setattr(ask_api, "get_ask_deps", lambda: _deps())
    r = authed.post("/api/ask", json={"question": "anything?"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert "event: meta" in r.text and "event: done" in r.text
    convos = authed.get("/api/conversations").json()
    assert convos[0]["title"] == "anything?"
    detail = authed.get(f"/api/conversations/{convos[0]['id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert authed.delete(f"/api/conversations/{convos[0]['id']}").status_code == 204
