from app.models import Reel
from app.pipeline.captions import parse_vtt, pick_caption_track
from app.pipeline.fetch import DownloadResult
from app.pipeline.steps import process_reel
from tests.fakes import FakeTranscriber, make_deps, make_video

VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.500 --> 00:00:02.000
Open with the payoff,

00:00:02.000 --> 00:00:04.250 align:start position:0%
not the <c>setup</c>.

00:00:04.250 --> 00:00:05.000
not the setup.
"""


def test_parse_vtt_segments_dedupes_rolling_lines():
    assert parse_vtt(VTT) == [{"start": 0.5, "end": 2.0, "text": "Open with the payoff,"},
                              {"start": 2.0, "end": 4.25, "text": "not the setup."}]


def test_pick_prefers_manual_then_original_language():
    info = {"language": "hi", "subtitles": {"en": [{"ext": "vtt", "url": "m-en"}], "hi": [{"ext": "vtt", "url": "m-hi"}]},
            "automatic_captions": {"hi": [{"ext": "vtt", "url": "a-hi"}]}}
    assert pick_caption_track(info) == ("hi", "m-hi", "manual")
    assert pick_caption_track({"language": "en", "subtitles": {}, "automatic_captions": {"en": [{"ext": "vtt", "url": "a"}]}}) is None
    assert pick_caption_track({"subtitles": {"en-US": [{"ext": "json3", "url": "x"}, {"ext": "vtt", "url": "v"}]}}) == ("en-US", "v", "manual")


def test_captions_skip_whisper(db_session, tmp_path):
    class YT:
        def download(self, url, dest, cookies):
            v = make_video(dest / "original.mp4", seconds=3)
            return DownloadResult(video_path=v, caption="d", captions=[{"start": 0.5, "end": 2.0, "text": "Open with the payoff."}],
                                  captions_lang="en")
    r = Reel(kind="youtube", source_key="yt:c", url="https://www.youtube.com/watch?v=c", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path, fetchers={"youtube": YT()}, transcriber=FakeTranscriber())
    process_reel(db_session, r.id, deps)
    assert deps.transcriber.calls == 0
    assert r.transcript_original == "Open with the payoff." and r.transcript_lang == "en"
    assert r.transcript_segments[0]["start"] == 0.5 and r.features["captions"] == "manual"
