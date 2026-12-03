from app.models import Reel
from app.pipeline.understand import InsightOut, build_prompt, understand_step
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis


def test_prompt_shows_timestamped_transcript():
    segs = [{"start": 1.0, "end": 3.0, "text": "Open with the payoff."}, {"start": 72.4, "end": 75, "text": "Show movement."}]
    p = build_prompt(frame_names=[], transcript="Open with the payoff. Show movement.", transcript_en="", caption=None,
                     note=None, screen_text="", existing_topics=[], segments=segs)
    assert "[1s] Open with the payoff." in p and "[72s] Show movement." in p and "at_s" in p


def test_insight_timestamp_stored_and_exposed(authed, db_session, tmp_path):
    r = Reel(source_key="TS", url="u", status="ready", transcript_segments=[{"start": 1, "end": 3, "text": "x"}])
    db_session.add(r); db_session.flush()
    a = analysis(insights=[InsightOut(text="Open with the payoff", importance="core", question="q?", answer="a", at_s=72.4),
                           InsightOut(text="General idea", importance="supporting", question="q?", answer="a", at_s=-1)])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a)); db_session.flush()
    d = authed.get(f"/api/reels/{r.id}").json()
    assert [i["at_s"] for i in d["insights"]] == [72.4, None]
    assert d["transcript_segments"][0]["text"] == "x"


def test_real_analyzer_accepts_what_understand_step_passes(db_session, tmp_path, monkeypatch):
    """Guards the contract the fake analyzer can't: LLMAnalyzer must accept every kwarg understand_step sends."""
    import app.pipeline.understand as u
    seen = {}

    def fake_run(prompt, schema, **k):
        seen["prompt"] = prompt
        return analysis().model_dump()
    monkeypatch.setattr(u, "structured", fake_run)
    r = Reel(source_key="CA", url="u", transcript_original="Open with the payoff.", transcript_lang="en",
             transcript_segments=[{"start": 12.0, "end": 14.0, "text": "Open with the payoff."}])
    db_session.add(r); db_session.flush()
    understand_step(db_session, r, Storage(tmp_path), u.LLMAnalyzer("sonnet"))
    assert "[12s] Open with the payoff." in seen["prompt"]
