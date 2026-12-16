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


AUTO_VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.000 align:start position:0%

open<00:00:00.500><c> with</c><00:00:00.900><c> the</c><00:00:01.200><c> payoff</c>

00:00:02.000 --> 00:00:02.010 align:start position:0%
open with the payoff


00:00:02.010 --> 00:00:04.000 align:start position:0%
open with the payoff
not<00:00:02.500><c> the</c><00:00:03.000><c> setup</c>
"""


def test_parse_rolling_auto_captions_keeps_each_line_once():
    assert parse_vtt(AUTO_VTT, auto=True) == [{"start": 0.0, "end": 2.0, "text": "open with the payoff"},
                                              {"start": 2.01, "end": 4.0, "text": "not the setup"}]


def test_auto_captions_only_for_long_videos_without_manual_ones():
    auto = {"en-orig": [{"ext": "vtt", "url": "a-orig"}], "en": [{"ext": "vtt", "url": "a-en"}],
            "fr": [{"ext": "vtt", "url": "a-fr"}]}  # fr: a machine translation
    info = {"language": "en", "subtitles": {}, "automatic_captions": auto}
    assert pick_caption_track(info) is None  # short videos: our Whisper is better
    assert pick_caption_track(info, allow_auto=True) == ("en-orig", "a-orig", "auto")
    assert pick_caption_track({"subtitles": {}, "automatic_captions": auto}, allow_auto=True)[0] == "en-orig"
    assert pick_caption_track({"subtitles": {}, "automatic_captions": {"fr": auto["fr"]}}, allow_auto=True) is None
    manual = {**info, "subtitles": {"en": [{"ext": "vtt", "url": "m"}]}}
    assert pick_caption_track(manual, allow_auto=True) == ("en", "m", "manual")  # the creator's own still win


def test_youtube_downloader_uses_auto_captions_past_the_configured_length(monkeypatch):
    from app.pipeline import fetch
    from app.pipeline.fetch import YtDlpDownloader
    from app.pipeline.registry import FetchOptions

    seen = []
    monkeypatch.setattr(fetch, "_fetch_captions", lambda info, allow_auto=False: seen.append(allow_auto) or (None, None, "manual"))
    d = YtDlpDownloader()
    d.configure(FetchOptions())  # default: past 15 minutes
    d.captions({"duration": 600}), d.captions({"duration": 3600}), d.captions({})
    d.configure(FetchOptions(youtube_auto_captions_over_s=0))  # 0 = never
    d.captions({"duration": 3600})
    assert seen == [False, True, False, False]


def test_auto_captions_skip_whisper_and_are_marked(db_session, tmp_path):
    class YT:
        def download(self, url, dest, cookies):
            v = make_video(dest / "original.mp4", seconds=3)
            return DownloadResult(video_path=v, caption="d", captions=[{"start": 0.0, "end": 2.0, "text": "open with the payoff"}],
                                  captions_lang="en", captions_kind="auto")
    r = Reel(kind="youtube", source_key="yt:auto", url="https://www.youtube.com/watch?v=a", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path, fetchers={"youtube": YT()}, transcriber=FakeTranscriber())
    process_reel(db_session, r.id, deps)
    assert deps.transcriber.calls == 0 and r.features["captions"] == "auto"
    assert r.transcript_original == "open with the payoff"
