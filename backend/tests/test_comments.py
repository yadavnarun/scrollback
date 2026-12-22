from types import SimpleNamespace

import pytest

from app.models import Reel
from app.pipeline.comments import clean, comment_lines, from_ytdlp
from app.pipeline.fetch import DownloadResult, YtDlpDownloader, fetch_step
from app.pipeline.understand import Audience, build_prompt, understand_step
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis


def test_clean_keeps_what_is_worth_reading():
    got = clean([{"text": "🔥🔥"}, {"text": "@friend_name"}, {"text": "Why the carrot?", "likes": 3},
                 {"text": "why the CARROT", "likes": 1}, {"text": "Love it", "likes": 90},
                 {"text": "Made in Blender", "likes": 0, "creator": True}, {"text": None}], 40)
    assert [c["text"] for c in got] == ["Made in Blender", "Love it", "Why the carrot?"]
    assert len(clean([{"text": f"comment {chr(97 + i)}x"} for i in range(9)], 4)) == 4
    assert len(clean([{"text": "long " * 500}], 4)[0]["text"]) <= 401


def test_commenters_are_not_kept_and_the_creator_is_recognised():
    info = {"extractor_key": "Instagram", "channel": "maker", "comments": [
        {"text": "It's a macro lens", "author": "maker", "author_id": "1"},
        {"text": "How was this shot?", "author": "somebody", "author_id": "2", "like_count": 5}]}
    got = from_ytdlp(info, 40)
    assert got == [{"text": "It's a macro lens", "likes": 0, "creator": True}, {"text": "How was this shot?", "likes": 5}]
    assert comment_lines({"comments": got}) == ["- [the creator] It's a macro lens", "- [5 likes] How was this shot?"]
    assert comment_lines(None) == []


def _reel(s, **kw):
    r = Reel(**{"kind": "youtube", "source_key": "C1", "url": "https://y/c1", "status": "processing",
                "transcript_original": "Some speech.", "transcript_lang": "en", **kw})
    s.add(r); s.flush()
    return r


def _gives(result):
    return SimpleNamespace(download=lambda *a: result)


def test_fetch_keeps_comments_and_a_source_without_them_changes_nothing(db_session, tmp_path):
    r = _reel(db_session)
    said = [{"text": "Why the carrot?", "likes": 3}]
    fetch_step(db_session, r, Storage(tmp_path), _gives(DownloadResult(video_path=None, comments=said)))
    assert r.features["comments"] == said
    fetch_step(db_session, r, Storage(tmp_path), _gives(DownloadResult(video_path=None)))  # couldn't read them now
    assert r.features["comments"] == said
    fetch_step(db_session, r, Storage(tmp_path), _gives(DownloadResult(video_path=None, comments=[])))
    assert "comments" not in r.features


def _analyzer(audience):
    a = FakeAnalyzer(analysis())
    a.result.audience, a.uses_comments = audience, True
    return a


def test_audience_is_written_from_comments_only(db_session, tmp_path):
    seen = Audience(reaction="People ask about the carrot.", draws=["The unexplained carrot"])
    r = _reel(db_session, features={"comments": [{"text": "Why the carrot?", "likes": 3}]})
    a = _analyzer(seen)
    understand_step(db_session, r, Storage(tmp_path), a)
    assert a.last_kwargs["comments"] == ["- [3 likes] Why the carrot?"]
    assert r.features["audience"] == {"reaction": "People ask about the carrot.", "draws": ["The unexplained carrot"]}
    # No comments seen: whatever the model writes about an audience is a guess, and an old one goes.
    r.features = {"audience": r.features["audience"]}
    understand_step(db_session, r, Storage(tmp_path), _analyzer(seen))
    assert "audience" not in r.features
    # A discussion's comments are part of its text (Reddit, Hacker News).
    r.body_text = "Title\n\nTop comments:\n- a: hi"
    understand_step(db_session, r, Storage(tmp_path), _analyzer(seen))
    assert r.features["audience"]["draws"] == ["The unexplained carrot"]


def test_prompt_has_the_comments():
    kw = dict(frame_names=[], transcript="t", transcript_en="", caption=None, note=None, screen_text="", existing_topics=[])
    assert "<comments>\n- Why the carrot?\n</comments>" in build_prompt(**kw, comments=["- Why the carrot?"])
    assert "\n<comments>\n" not in build_prompt(**kw)


class _Ydl:
    """yt_dlp.YoutubeDL whose comments break."""
    message, calls = "Unable to extract comments", []

    def __init__(self, params):
        self.params = params

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def extract_info(self, url, download):
        import yt_dlp

        self.calls.append(self.params.get("getcomments"))
        if self.params.get("getcomments"):
            raise yt_dlp.utils.DownloadError(self.message)
        return {"id": "x", "vcodec": "h264", "extractor_key": "Youtube", "automatic_captions": {}}

    def prepare_filename(self, info):
        return str(self.params["outtmpl"]).replace("%(ext)s", "mp4")


@pytest.mark.parametrize("message,calls", [("Unable to extract comments", [True, False]), ("Video unavailable", [True, False]),
                                           ("login required", [True])])
def test_broken_comments_never_lose_the_save(monkeypatch, tmp_path, message, calls):
    import yt_dlp

    from app.pipeline.fetch import DownloadFailed

    (tmp_path / "original.mp4").write_bytes(b"x")
    monkeypatch.setattr(yt_dlp, "YoutubeDL", type("Y", (_Ydl,), {"message": message, "calls": (seen := [])}))
    d = YtDlpDownloader()
    d.configure(SimpleNamespace(comments=40))
    if calls == [True]:  # refused by the site: asking again would only make it worse
        with pytest.raises(DownloadFailed):
            d.download("https://y/x", tmp_path, None)
    else:
        assert d.download("https://y/x", tmp_path, None).comments is None
    assert seen == calls
