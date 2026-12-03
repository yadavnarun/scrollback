import httpx
import pytest

from app.pipeline.fetch import DownloadBlocked, DownloadFailed, TemporaryFailure
from app.pipeline.fetchers import InstagramFetcher, parse_compact

JPEG = b"\xff\xd8\xff\xe0cover"
HTML = """<html><head>
<meta property="og:title" content="National Geographic on Instagram: &quot;Chase waterfalls&quot;" />
<meta property="og:image" content="https://scontent.cdninstagram.com/v/cover.jpg?x=1&amp;y=2" />
<meta property="og:description" content="15K likes, 141 comments - natgeo on November 29, 2026: &quot;Chase waterfalls in Cocachimba, wander the ancient walls of Ku&#xe9;lap.&quot;" />
</head></html>"""


class Blocked:
    def __init__(self, err): self.err = err
    def download(self, url, dest, cookies): raise self.err


class Works:
    def download(self, url, dest, cookies):
        from app.pipeline.fetch import DownloadResult
        return DownloadResult(video_path="VIDEO")


def http(html=HTML):
    def handler(req):
        if "cdninstagram" in str(req.url):
            return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})
        assert "facebookexternalhit" in req.headers["user-agent"]
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_falls_back_to_preview_when_blocked(tmp_path):
    r = InstagramFetcher(Blocked(DownloadBlocked("login required")), http()).download(
        "https://www.instagram.com/reel/X/", tmp_path, None)
    assert r.video_path is None and len(r.image_paths) == 1
    assert r.caption == "Chase waterfalls in Cocachimba, wander the ancient walls of Kuélap."
    assert (r.uploader_handle, r.like_count, r.comment_count) == ("natgeo", 15000, 141)
    assert r.raw["preview_only"] is True


def test_uses_video_when_download_works(tmp_path):
    assert InstagramFetcher(Works(), http()).download("u", tmp_path, None).video_path == "VIDEO"


def test_temporary_failures_are_not_masked(tmp_path):
    with pytest.raises(TemporaryFailure):
        InstagramFetcher(Blocked(TemporaryFailure("429")), http()).download("u", tmp_path, None)


def test_original_error_when_preview_missing(tmp_path):
    with pytest.raises(DownloadBlocked):
        InstagramFetcher(Blocked(DownloadBlocked("login")), http("<html></html>")).download("u", tmp_path, None)


@pytest.mark.parametrize("s,n", [("15K", 15000), ("1.2M", 1200000), ("141", 141), ("3,402", 3402), ("x", None)])
def test_parse_compact(s, n):
    assert parse_compact(s) == n


def test_partial_flag_set_by_pipeline(db_session, tmp_path):
    from app.models import Reel
    from app.pipeline.steps import process_reel
    from tests.fakes import make_deps

    r = Reel(kind="instagram", source_key="ig:P", url="https://www.instagram.com/reel/P/", status="queued",
             current_step="fetch"); db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path, fetchers={"instagram": InstagramFetcher(Blocked(DownloadBlocked("login")), http())})
    process_reel(db_session, r.id, deps)
    assert r.status == "ready" and r.features.get("partial") is True and r.caption.startswith("Chase")
