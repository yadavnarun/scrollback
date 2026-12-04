"""The learned owner profile: building, owner edits winning, rebuild schedule, and use in prompts."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.learning import record
from app.models import Event, Insight, Job, Profile, Reel, Topic
from app.profile import (MAX_CONTEXT, NEUTRAL, build_profile, clip_context, enqueue_profile_if_due, gather_inputs,
                         owner_context, rebuild_due, render_inputs, set_owner_edit)


class FakeWriter:
    def __init__(self, markdown="## Interests\n- Hardware hacks, deep", context="The owner builds hardware hacks."):
        self.markdown, self.context, self.evidence, self.condensed = markdown, context, [], []

    def write(self, evidence):
        self.evidence.append(evidence)
        return {"markdown": self.markdown, "prompt_context": self.context}

    def condense(self, markdown):
        self.condensed.append(markdown)
        return "The owner (edited) wants terminal commands."


@pytest.fixture(autouse=True)
def _clean(db_session):
    db_session.execute(Event.__table__.delete()); db_session.execute(Profile.__table__.delete())
    db_session.execute(Job.__table__.delete())
    db_session.flush()


def _library(s, n=6):
    t = Topic(name="Hardware Hacks P"); s.add(t); s.flush()
    reels = []
    for k in range(n):
        r = Reel(source_key=f"PR{k}", url="u", status="ready", title=f"ESP32 trick {k}", tags=["esp32", "soldering"])
        r.topics = [t]; s.add(r); s.flush(); reels.append(r)
    return reels


def test_owner_context_falls_back_to_neutral(db_session):
    assert owner_context(db_session) == NEUTRAL


def test_build_profile_from_library_and_signals(db_session):
    reels = _library(db_session)
    hot = reels[2]
    record(db_session, "item_dwell", reel_id=hot.id, seconds=240)
    record(db_session, "recall_on", reel_id=hot.id, text="Flash the ESP32 over USB-C")
    i = Insight(reel_id=reels[0].id, position=0, text="Like and subscribe for more", feedback="not_useful")
    db_session.add(i)
    record(db_session, "search_click", reel_id=hot.id, q="esp32 deep sleep", position=1)
    record(db_session, "ask", q="Which coding agent handles big repos?")
    record(db_session, "topics_changed", reel_id=hot.id, **{"from": ["Psychology"], "to": ["Hardware Hacks P"]})
    db_session.flush()

    inputs = gather_inputs(db_session)
    assert inputs["items"] >= 6 and inputs["engaged"][0].startswith("ESP32 trick 2")
    evidence = render_inputs(inputs)
    for s in ("Hardware Hacks P", "esp32", "Flash the ESP32", "Like and subscribe", "esp32 deep sleep",
              "Which coding agent", "Psychology"):
        assert s in evidence

    w = FakeWriter()
    p = build_profile(db_session, w)
    assert p.markdown.startswith("## Interests") and p.prompt_context == "The owner builds hardware hacks."
    assert p.signals_count == 5 and p.items_count >= 6 and p.built_at is not None
    assert owner_context(db_session) == "The owner builds hardware hacks."


def test_clip_context_is_plain_and_capped():
    long = "## Head\n- **Bold** point. " + "Another sentence here. " * 80
    out = clip_context(long)
    assert len(out) <= MAX_CONTEXT and "#" not in out and "**" not in out and out.endswith(".")


def test_owner_edit_wins_until_reset(db_session):
    _library(db_session)
    build_profile(db_session, FakeWriter())
    p = set_owner_edit(db_session, "## Me\n- I want **terminal commands**, not theory")
    assert p.prompt_context == "Me I want terminal commands, not theory"   # immediate local condense
    assert db_session.scalar(select(Job).where(Job.kind.startswith("build_profile:condense"))) is not None
    # A rebuild refreshes the learned text but the owner's edit keeps driving prompts.
    build_profile(db_session, FakeWriter(markdown="## Interests\n- New", context="Learned v2"))
    assert p.markdown == "## Interests\n- New" and p.learned_context == "Learned v2"
    assert owner_context(db_session) == "Me I want terminal commands, not theory"
    set_owner_edit(db_session, None)
    assert owner_context(db_session) == "Learned v2" and p.owner_edited_markdown is None


def test_condense_job_through_handle_job(db_session):
    from app.pipeline.steps import handle_job

    _library(db_session)
    set_owner_edit(db_session, "I build robots")
    w = FakeWriter()
    job = db_session.scalar(select(Job).where(Job.kind.startswith("build_profile:condense")))
    handle_job(db_session, job, SimpleNamespace(profile_writer=w))
    assert w.condensed == ["I build robots"] and owner_context(db_session).startswith("The owner (edited)")
    handle_job(db_session, Job(kind="build_profile"), SimpleNamespace(profile_writer=w))
    assert len(w.evidence) == 1


def test_rebuild_schedule(db_session):
    now = datetime.now(timezone.utc)
    reels = _library(db_session, n=4)
    assert not rebuild_due(db_session, now)                    # too little to learn from
    db_session.add(Reel(source_key="PR-extra", url="u", status="ready")); db_session.flush()
    assert rebuild_due(db_session, now)                        # first profile
    build_profile(db_session, FakeWriter(), now=now)
    later = now + timedelta(hours=7)
    assert not rebuild_due(db_session, later)                  # nothing new
    for _ in range(15):
        record(db_session, "item_open", reel_id=reels[0].id)
    db_session.flush()
    assert not rebuild_due(db_session, now + timedelta(hours=1))   # at most every 6 h
    assert rebuild_due(db_session, later)                      # ≥ 15 new signals
    assert enqueue_profile_if_due(db_session, later)
    assert db_session.scalar(select(Job).where(Job.kind.startswith("build_profile"), Job.status == "pending"))
    set_owner_edit(db_session, "mine")
    assert not rebuild_due(db_session, later)                  # owner's edit: no automatic rebuilds


def test_maintenance_enqueues_profile(db_session, monkeypatch):
    from app import tidy

    _library(db_session)
    monkeypatch.setattr(tidy, "maintenance_due", lambda s: False)
    monkeypatch.setattr(db_session, "commit", db_session.flush)
    tidy.enqueue_maintenance(db_session)
    assert db_session.scalar(select(Job).where(Job.kind.startswith("build_profile")))


def test_profile_api(authed, db_session):
    empty = authed.get("/api/profile").json()
    assert empty["markdown"] == "" and empty["edited"] is False
    _library(db_session)
    build_profile(db_session, FakeWriter()); db_session.commit()
    got = authed.get("/api/profile").json()
    assert got["markdown"].startswith("## Interests") and got["built_at"] and got["edited"] is False
    edited = authed.put("/api/profile", json={"markdown": "I make creative-coding art"}).json()
    assert edited["edited"] and edited["markdown"] == "I make creative-coding art"
    assert edited["learned_markdown"].startswith("## Interests") and edited["rebuilding"]
    reset = authed.put("/api/profile", json={"markdown": None}).json()
    assert reset["edited"] is False and reset["prompt_context"] == "The owner builds hardware hacks."
    assert authed.post("/api/profile/rebuild").json() == {"queued": True}
    assert db_session.scalar(select(Job).where(Job.kind.startswith("build_profile")))


# ---- wiring into prompts ----

def test_understand_prompt_uses_learned_owner_not_a_fixed_persona(db_session, tmp_path):
    from app.pipeline.understand import build_prompt, understand_step
    from app.storage import Storage
    from tests.fakes import FakeAnalyzer

    base = dict(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                existing_topics=[])
    p = build_prompt(**base, owner="The owner builds hardware hacks and AI coding agents.")
    assert "psychology, history and business" not in p and "make online content" not in p
    assert "<about_owner>\nThe owner builds hardware hacks and AI coding agents.\n</about_owner>" in p
    assert "{owner}" not in p and "see <about_owner>" in p
    assert "Not much is known" in build_prompt(**base)

    _library(db_session)
    build_profile(db_session, FakeWriter()); db_session.flush()
    r = Reel(source_key="PU", url="u"); db_session.add(r); db_session.flush()
    fa = FakeAnalyzer()
    understand_step(db_session, r, Storage(tmp_path), fa)
    assert fa.last_kwargs["owner"] == "The owner builds hardware hacks."


def test_ask_answer_prompt_gets_owner_background(db_session, monkeypatch):
    import app.ask as ask
    from tests.fakes import FakeEmbedder

    seen = {}
    monkeypatch.setattr(ask, "stream", lambda prompt, **kw: (seen.__setitem__("prompt", prompt), iter(["ok"]))[1])
    src = [ask.Source(n=1, reel_id=1, title="t", creator_handle=None, text="x")]
    list(ask.LLMAnswerer().stream_answer("q?", [], src, owner="The owner builds robots."))
    assert "<about_the_asker>\nThe owner builds robots.\n</about_the_asker>" in seen["prompt"]
    list(ask.LLMAnswerer().stream_answer("q?", [], src))
    assert "about_the_asker" not in seen["prompt"]

    class Answerer:
        uses_owner = True

        def __init__(self):
            self.owner = None

        def stream_answer(self, question, history, sources, owner=None):
            self.owner = owner
            yield "fine"

    _library(db_session)
    build_profile(db_session, FakeWriter()); db_session.flush()
    monkeypatch.setattr(ask, "gather_sources", lambda *a, **k: src)
    deps = ask.AskDeps(embedder=FakeEmbedder(), planner=SimpleNamespace(plan=lambda q, h: []), answerer=Answerer())
    list(ask.ask_events(db_session, deps, None, "what do I know about ESP32?"))
    assert deps.answerer.owner == "The owner builds hardware hacks."
