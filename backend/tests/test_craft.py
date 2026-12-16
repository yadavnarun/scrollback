import numpy as np

from app.models import Reel
from app.pipeline.craft import (CraftAnalysis, LLMCraftAnalyst, Technique, audio_onsets, contact_sheets, craft_step,
                                fit_similarity, motion_profile, summarize, windows)
from app.pipeline.understand import build_prompt
from app.storage import Storage
from tests.fakes import make_video


class FakeCraft:
    def __init__(self, error=None):
        self.kwargs, self.error = None, error

    def analyze(self, **kw):
        self.kwargs = kw
        if self.error:
            raise self.error
        return CraftAnalysis(how_its_made="AI image-to-video from photos.", pacing="slow", difficulty="medium",
                             style_tags=["AI Video", "push-in"],
                             techniques=[Technique(name="AI image-to-video", category="ai", start_s=3, evidence="objects morph",
                                                   confidence="high", how_to="Kling start/end frames")])


def test_similarity_fit_separates_flat_moves_from_parallax():
    ys, xs = np.mgrid[-50:50:5, -50:50:5]
    px, py = xs.ravel().astype(float), ys.ravel().astype(float)
    tx, ty, s, r, resid = fit_similarity(np.full_like(px, 3.0), np.zeros_like(py), px, py)   # pure pan
    assert abs(tx - 3) < 1e-6 and resid < 1e-6
    _, _, s, _, resid = fit_similarity(0.02 * px, 0.02 * py, px, py)                         # pure zoom
    assert abs(s - 0.02) < 1e-6 and resid < 1e-6
    depth = np.where(py > 0, 4.0, 0.5)                                                          # near/far layers move differently
    assert fit_similarity(depth, np.zeros_like(py), px, py)[4] > 0.5


def test_windows_split_long_shots_and_cap():
    w = windows([(0.0, 2.0), (2.0, 11.0)])
    assert w[0] == (0.0, 2.0) and len(w) == 4
    assert len(windows([(i, i + 1.0) for i in range(100)])) == 20


def test_summary_counts_cuts_on_beats():
    text = summarize([{"t": 0.5, "pan": 1, "zoom": 0, "rot": 0, "parallax": 2, "change": 5}],
                     [(0, 2), (2, 4), (4, 6)], [2.03, 5.0], 120.0, 6.0)
    assert "3 shots" in text and "1/2 cuts within 90 ms" in text and "CUT" in text


def test_signals_and_sheets_on_a_real_video(tmp_path):
    v = make_video(tmp_path / "v.mp4", seconds=4)
    rows = motion_profile(v)
    assert rows and {"pan", "zoom", "parallax", "change"} <= rows[0].keys()
    onsets, bpm = audio_onsets(v)
    assert isinstance(onsets, list)
    sheets = contact_sheets(v, windows([(0.0, 4.0)]), tmp_path / "craft")
    assert sheets and sheets[0].exists()


def test_audio_onsets_find_a_click_track_and_its_tempo(tmp_path):
    import subprocess

    # 8 s of 120 BPM clicks (a 30 ms 1 kHz burst every 0.5 s) muxed under a test pattern
    v = tmp_path / "clicks.mp4"
    clicks = "aevalsrc='if(lt(mod(t\\,0.5)\\,0.03)\\,0.8*sin(2*PI*1000*t)\\,0)':s=22050:d=8"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x284:rate=12:duration=8",
                    "-f", "lavfi", "-i", clicks, "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(v)], check=True)
    onsets, bpm = audio_onsets(v)
    assert 12 <= len(onsets) <= 17 and all(isinstance(t, float) for t in onsets)
    assert all(min(abs(t - 0.5 * k) for k in range(17)) < 0.06 for t in onsets)  # each onset sits on a click
    assert abs(bpm - 120) < 6


def test_audio_onsets_without_audio(tmp_path):
    assert audio_onsets(make_video(tmp_path / "silent.mp4", seconds=2, audio=False)) == ([], 0.0)


def test_craft_step_stores_analysis_and_never_fails_the_item(db_session, tmp_path):
    st = Storage(tmp_path)
    r = Reel(source_key="C1", url="u", duration_s=4, caption="made with AI", features={"shots": [[0, 4]]})
    db_session.add(r); db_session.flush()
    v = make_video(st.reel_dir(r.id) / "video.mp4", seconds=4)
    r.video_path = st.relative(v)
    fake = FakeCraft()
    craft_step(db_session, r, st, fake)
    c = r.features["craft"]
    assert c["how_its_made"].startswith("AI") and c["style_tags"] == ["AI video", "push-in"]
    assert fake.kwargs["sheets"] and "Duration" in fake.kwargs["signals"] and fake.kwargs["caption"] == "made with AI"
    again = FakeCraft(error=RuntimeError("claude down"))
    craft_step(db_session, r, st, again)  # same video and words: the analysis is reused, no AI call
    assert again.kwargs is None and "craft_error" not in r.features
    r.caption = "made with AI, edited"  # different inputs: analysed again
    craft_step(db_session, r, st, again)
    assert "craft_error" in r.features and r.features["craft"]["how_its_made"]   # old analysis kept, item not failed


def test_craft_step_skips_items_without_video(db_session, tmp_path):
    r = Reel(source_key="C2", url="u", kind="web")
    db_session.add(r); db_session.flush()
    craft_step(db_session, r, Storage(tmp_path), FakeCraft())
    assert "craft" not in (r.features or {})


def test_cli_craft_analyst_accepts_step_kwargs():
    import inspect
    params = inspect.signature(LLMCraftAnalyst.analyze).parameters
    assert {"sheet_dir", "sheets", "signals", "caption", "transcript", "vocabulary"} <= params.keys()


def test_craft_reuses_existing_technique_spellings(db_session, tmp_path):
    _crafted(db_session, "V1", ["ai video", "beat-synced cuts"])
    st = Storage(tmp_path)
    r = Reel(source_key="V2", url="u", duration_s=4, features={"shots": [[0, 4]]})
    db_session.add(r); db_session.flush()
    r.video_path = st.relative(make_video(st.reel_dir(r.id) / "video.mp4", seconds=4))
    fake = FakeCraft()
    fake_result = fake.analyze
    def analyze(**kw):
        res = fake_result(**kw); res.style_tags = ["Beat synced cuts", "hard cuts", "AI Videos"]; return res
    fake.analyze = analyze
    craft_step(db_session, r, st, fake)
    assert dict(fake.kwargs["vocabulary"]) == {"ai video": 1, "beat-synced cuts": 1}
    assert r.features["craft"]["style_tags"] == ["beat-synced cuts", "ai video"]


def test_understand_prompt_includes_craft():
    p = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                     existing_topics=[], craft="Gaussian splat fly-through")
    assert "<how_it_was_made>" in p and "Gaussian splat" in p


def _crafted(db_session, key, tags):
    r = Reel(source_key=key, url="u", status="ready", title=key,
             features={"craft": {"how_its_made": "Portal transition through a laptop screen.", "style_tags": tags,
                                 "techniques": [{"name": "Laptop portal", "how_to": "Push the phone into the screen",
                                                 "confidence": "high"}]}})
    db_session.add(r); db_session.flush()
    return r


def test_techniques_endpoint_and_list_filter(authed, db_session):
    _crafted(db_session, "T1", ["ai video", "whip pan transitions"]); _crafted(db_session, "T2", ["ai video"])
    db_session.commit()
    assert authed.get("/api/techniques").json()[0] == {"technique": "ai video", "count": 2}
    items = authed.get("/api/reels", params={"technique": "whip pan transitions"}).json()["items"]
    assert [i["title"] for i in items] == ["T1"]


def test_index_adds_a_craft_chunk(db_session):
    from sqlalchemy import select
    from app.models import Chunk
    from app.pipeline.index import index_step
    from tests.fakes import FakeEmbedder
    r = _crafted(db_session, "T3", ["portal transitions"])
    index_step(db_session, r, FakeEmbedder())
    texts = db_session.scalars(select(Chunk.text).where(Chunk.reel_id == r.id, Chunk.kind == "craft")).all()
    assert texts and "Laptop portal: Push the phone into the screen" in texts[0]
