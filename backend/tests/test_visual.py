import json
import subprocess

import pytest

from app.models import Reel
from app.pipeline.visual import Candidate, candidate_times, merge_lines, select_keyframes, visual_step
from app.storage import Storage
from tests.fakes import FakeOcr, FakeShotDetector, make_video


class H:  # stand-in perceptual hash: distance = |a-b|
    def __init__(self, v): self.v = v
    def __sub__(self, o): return abs(self.v - o.v)


def test_candidate_times_midpoints_and_long_shots():
    times = candidate_times([(0.0, 2.0), (2.0, 9.0)], max_candidates=40)
    assert 1.0 in times  # midpoint of short shot
    assert [t for t in times if 2.0 <= t < 9.0] == [3.0, 5.0, 5.5, 7.0]  # every 2s + midpoint, sorted


def test_candidate_times_capped():
    times = candidate_times([(0.0, 600.0)], max_candidates=40)
    assert len(times) == 40 and times == sorted(times)


def test_select_keeps_new_text_and_new_visuals_drops_duplicates():
    c = [
        Candidate(t=0.5, path=None, hash=H(0), lines=["HOOK LINE"]),
        Candidate(t=1.5, path=None, hash=H(1), lines=["HOOK LINE"]),        # same look, same text -> drop
        Candidate(t=2.5, path=None, hash=H(2), lines=["HOOK LINE", "Step 1"]),  # new text -> keep
        Candidate(t=3.5, path=None, hash=H(40), lines=[]),                  # new visual -> keep
        Candidate(t=4.5, path=None, hash=H(41), lines=[]),                  # dup visual -> drop
    ]
    assert [k.t for k in select_keyframes(c, max_frames=10)] == [0.5, 2.5, 3.5]


def test_select_caps_evenly_and_keeps_first():
    c = [Candidate(t=float(i), path=None, hash=H(i * 100), lines=[]) for i in range(20)]
    kept = select_keyframes(c, max_frames=5)
    assert len(kept) == 5 and kept[0].t == 0.0 and [k.t for k in kept] == sorted(k.t for k in kept)


def test_merge_lines_dedupes_case_and_space_in_order():
    assert merge_lines([["Hello  World", "x"], ["hello world", "Second"]]) == "Hello World\nSecond"


def test_merge_lines_drops_noise():
    assert merge_lines([["@creator.handle", "a", "Real text here"]]) == "Real text here"


def test_visual_step_writes_frames_and_screen_text(db_session, tmp_path):
    st = Storage(tmp_path)
    r = Reel(source_key="V1", url="u"); db_session.add(r); db_session.flush()
    v = make_video(st.reel_dir(r.id) / "video.mp4", seconds=6)
    r.video_path = st.relative(v)
    ocr = FakeOcr([["First point"], ["First point"], ["Second point"]])
    visual_step(db_session, r, st, FakeShotDetector([(0.0, 2.0), (2.0, 4.0), (4.0, 6.0)]), ocr, max_frames=10)
    frames_dir = st.absolute(r.frames_dir)
    meta = json.loads((frames_dir / "frames.json").read_text())
    assert len(list(frames_dir.glob("*.jpg"))) == len(meta) >= 1
    assert all({"t", "shot", "text", "file"} <= set(m) for m in meta)
    assert r.screen_text == "First point\nSecond point"
    assert ocr.calls >= 3


def test_visual_step_rerun_replaces_frames(db_session, tmp_path):
    st = Storage(tmp_path)
    r = Reel(source_key="V2", url="u"); db_session.add(r); db_session.flush()
    r.video_path = st.relative(make_video(st.reel_dir(r.id) / "video.mp4", seconds=4))
    visual_step(db_session, r, st, FakeShotDetector(), FakeOcr(), max_frames=10)
    n = len(list(st.absolute(r.frames_dir).glob("*.jpg")))
    visual_step(db_session, r, st, FakeShotDetector(), FakeOcr(), max_frames=10)
    assert len(list(st.absolute(r.frames_dir).glob("*.jpg"))) == n


@pytest.mark.slow
def test_transnet_finds_hard_cut(tmp_path):
    from app.pipeline.visual import TransNetShotDetector

    for name, color in [("a", "red"), ("b", "blue")]:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"color=c={color}:s=320x568:rate=24:duration=3", "-pix_fmt", "yuv420p",
                        str(tmp_path / f"{name}.mp4")], check=True)
    (tmp_path / "list.txt").write_text("file 'a.mp4'\nfile 'b.mp4'\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i",
                    str(tmp_path / "list.txt"), "-c", "copy", str(tmp_path / "cut.mp4")], check=True)
    shots = TransNetShotDetector().detect(tmp_path / "cut.mp4")
    assert len(shots) == 2 and abs(shots[1][0] - 3.0) < 0.3


@pytest.mark.slow
def test_easyocr_reads_text(tmp_path):
    from PIL import Image, ImageDraw, ImageFont

    from app.pipeline.visual import EasyOcrEngine

    im = Image.new("RGB", (720, 400), "white")
    ImageDraw.Draw(im).text((40, 160), "LOSS AVERSION", fill="black", font=ImageFont.load_default(size=64))
    im.save(tmp_path / "t.jpg")
    lines = EasyOcrEngine(["en", "hi"]).read(tmp_path / "t.jpg")
    assert any("LOSS" in l.upper() for l in lines)


def test_candidate_times_stay_clear_of_the_last_frame():
    times = candidate_times([(0.0, 30.0), (30.0, 61.6)])
    assert max(times) <= 61.6 - 0.3


def test_extract_frame_at_the_very_end_falls_back_instead_of_failing(tmp_path):
    from app.pipeline.visual import extract_frame
    video = make_video(tmp_path / "v.mp4", seconds=3)
    assert extract_frame(video, 2.99, tmp_path / "end.jpg") is not None   # last instant: retries earlier
    assert extract_frame(video, 1.0, tmp_path / "mid.jpg") is not None
    assert extract_frame(video, 50.0, tmp_path / "past.jpg") is None       # nothing there: skipped, not raised


# --- speed: skip work that can't change the result -------------------------------------------------------------

def _png(path, color, text=None):
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGB", (480, 854), color)
    if text:
        ImageDraw.Draw(im).text((40, 600), text, fill="white", font=ImageFont.load_default(size=36))
    im.save(path)
    return path


def test_dedupe_reuses_identical_frames_but_not_a_changed_caption(tmp_path):
    from app.pipeline.visual import dedupe_frames

    a = _png(tmp_path / "a.png", (30, 60, 90), "Step one")
    a2 = _png(tmp_path / "a2.png", (30, 60, 90), "Step one")       # same slide again
    b = _png(tmp_path / "b.png", (30, 60, 90), "Step two")         # only the caption changed
    c = _png(tmp_path / "c.png", (200, 40, 40))                    # new look
    assert dedupe_frames([a, a2, b, c]) == [0, 0, 2, 3]


def test_ocr_frames_reads_each_distinct_frame_once_and_copies_lines(tmp_path):
    from app.pipeline.visual import ocr_frames

    a = _png(tmp_path / "a.png", (30, 60, 90), "HOOK")
    a2 = _png(tmp_path / "a2.png", (30, 60, 90), "HOOK")
    b = _png(tmp_path / "b.png", (200, 40, 40), "NEXT")
    ocr = FakeOcr([["HOOK"], ["NEXT"]])
    assert ocr_frames(ocr, [a, a2, b]) == [["HOOK"], ["HOOK"], ["NEXT"]]
    assert ocr.calls == 2


def test_ocr_frames_prefers_read_many(tmp_path):
    from app.pipeline.visual import ocr_frames

    class Batch:
        def __init__(self): self.seen = None
        def read_many(self, paths): self.seen = list(paths); return [[p.stem] for p in paths]
        def read(self, p): raise AssertionError("per-frame read used")

    a, b = _png(tmp_path / "a.png", "black", "A"), _png(tmp_path / "b.png", "white")
    eng = Batch()
    assert ocr_frames(eng, [a, b]) == [["a"], ["b"]] and eng.seen == [a, b]


def test_extract_frames_keeps_order_and_skips_undecodable(tmp_path):
    from app.pipeline.visual import extract_frames

    video = make_video(tmp_path / "v.mp4", seconds=3)
    got = extract_frames(video, [0.5, 50.0, 2.0, 1.0], tmp_path)
    assert [t for t, _ in got] == [0.5, 2.0, 1.0] and all(p.exists() for _, p in got)


class _Rapid:
    def __init__(self, by_image): self.by_image = by_image
    def read_scored(self, image): return self.by_image[str(image)]


class _Easy:
    def __init__(self, by_image): self.by_image, self.calls = by_image, []
    def read(self, image): self.calls.append(str(image)); return self.by_image.get(str(image), [])


def test_menu_glyph_read_as_cjk_does_not_wake_easyocr():
    from app.pipeline.visual import HybridOcr

    # ☰ read as 三 / ✳ as 米 in a square box: an icon, not an unreadable script.
    rapid = _Rapid({"a": [("Speedrun", 0.95, 4.0), ("三", 0.8, 1.2)], "b": [("米", 0.97, 1.0), ("THE TRADE", 0.99, 5.0)]})
    easy = _Easy({})
    h = HybridOcr(rapid, easy)
    h.hindi = False
    assert h.read("a") == ["Speedrun"] and h.read("b") == ["THE TRADE"]
    assert easy.calls == []


def test_wide_cjk_box_still_wakes_easyocr_for_devanagari():
    from app.pipeline.visual import HybridOcr

    # Devanagari words come out of RapidOCR as CJK gibberish in a wide box (measured: '哭' at 2.6:1).
    rapid = _Rapid({"a": [("Music videos", 0.99, 6.0), ("哭", 0.58, 2.6)]})
    easy = _Easy({"a": ["Music videos", "दिल", "नातें"]})
    assert HybridOcr(rapid, easy).read("a") == ["Music videos", "दिल", "नातें"]


def test_read_many_matches_prepare_then_read():
    from app.pipeline.visual import HybridOcr

    frames = [f"f{i}" for i in range(7)]
    scored = {f: [(f"line {f}", 0.95, 5.0)] for f in frames}
    scored["f5"] = [("中中中", 0.6, 3.1)]  # one unsure frame
    easy_lines = {"f5": ["क्या आप जानते हैं"]}

    ref_easy = _Easy(easy_lines)
    ref = HybridOcr(_Rapid(scored), ref_easy)
    ref.prepare(frames)
    expected = [ref.read(f) for f in frames]

    easy = _Easy(easy_lines)
    h = HybridOcr(_Rapid(scored), easy, workers=3)
    assert h.read_many(frames) == expected
    assert sorted(easy.calls) == sorted(ref_easy.calls)


def test_read_many_hindi_reel_reads_devanagari_everywhere():
    from app.pipeline.visual import HybridOcr

    frames = ["a", "b", "c"]
    easy = _Easy({f: ["नमस्ते दोस्तों"] for f in frames})
    out = HybridOcr(_Rapid({f: [] for f in frames}), easy).read_many(frames)
    assert out == [["नमस्ते दोस्तों"]] * 3 and len(easy.calls) == 3  # sampled frame's result is reused


def test_read_many_survives_easyocr_failure():
    from app.pipeline.visual import HybridOcr

    class Broken:
        def read(self, image): raise RuntimeError("mps out of memory")

    out = HybridOcr(_Rapid({"a": [("HELLO", 0.99, 4.0)]}), Broken()).read_many(["a"])
    assert out == [["HELLO"]]


def test_conv3d_rewrite_is_exact():
    import torch

    from app.pipeline.visual import _conv3d_as_2d

    torch.manual_seed(0)
    x = torch.randn(2, 5, 12, 9, 16)
    for conv in (torch.nn.Conv3d(5, 7, (1, 3, 3), padding=(0, 1, 1), bias=False),
                 torch.nn.Conv3d(5, 7, (3, 1, 1), padding=(4, 0, 0), dilation=(4, 1, 1), bias=False),
                 torch.nn.Conv3d(5, 7, (3, 1, 1), padding=(1, 0, 0), bias=True)):
        fast = _conv3d_as_2d(conv)
        assert fast is not conv
        with torch.no_grad():
            assert torch.allclose(conv(x), fast(x), atol=1e-5)
    odd = torch.nn.Conv3d(5, 7, (3, 3, 3), padding=1)
    assert _conv3d_as_2d(odd) is odd  # not separable: left alone
