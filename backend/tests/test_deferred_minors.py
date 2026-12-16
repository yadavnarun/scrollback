from sqlalchemy import select

from app.models import Reel
from app.pipeline.fetch import DownloadResult
from app.pipeline.steps import process_reel
from tests.fakes import make_deps


class RedditFake:
    def download(self, url, dest, cookies):
        return DownloadResult(video_path=None, title="Post", body_text="Why did Rome fall? " * 10,
                              raw={"id": "abc123", "subreddit": "AskHistorians"})


def test_reddit_share_link_rekeyed_to_post_id(db_session, tmp_path):
    r = Reel(kind="reddit", source_key="reddit-share:Zx9", url="https://www.reddit.com/r/x/s/Zx9", status="queued",
             current_step="fetch"); db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, make_deps(tmp_path, fetchers={"reddit": RedditFake()}))
    assert r.source_key == "reddit:abc123" and r.url == "https://www.reddit.com/r/AskHistorians/comments/abc123/"


def test_reddit_rekey_skipped_when_post_already_saved(db_session, tmp_path):
    db_session.add(Reel(kind="reddit", source_key="reddit:abc123", url="u", status="ready")); db_session.flush()
    r = Reel(kind="reddit", source_key="reddit-share:Zx8", url="https://www.reddit.com/r/x/s/Zx8", status="queued",
             current_step="fetch"); db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, make_deps(tmp_path, fetchers={"reddit": RedditFake()}))
    assert r.source_key == "reddit-share:Zx8" and r.status == "ready"


def test_push_subscribe_requires_https(authed):
    bad = {"endpoint": "http://10.0.0.5/hook", "keys": {"p256dh": "k", "auth": "a"}}
    assert authed.post("/api/push/subscribe", json=bad).status_code == 422


def test_deleted_mid_processing_stops_quietly(db_session, tmp_path):
    r = Reel(source_key="ig:DEL", url="https://www.instagram.com/reel/DEL/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    rid = r.id

    class DeletesItself:
        def transcribe(self, wav):
            db_session.delete(db_session.get(Reel, rid)); db_session.flush()
            from app.pipeline.transcribe import Transcript
            return Transcript(text="", language=None, text_en="")

    deps = make_deps(tmp_path, transcriber=DeletesItself())
    process_reel(db_session, rid, deps)  # must not raise
    assert db_session.get(Reel, rid) is None
    assert not deps.storage.reel_dir(rid).exists() or not any(deps.storage.reel_dir(rid).iterdir())


def test_instagram_share_link_parsed_as_share_key():
    from app.sources import parse_source
    p = parse_source("https://www.instagram.com/share/reel/BAabc123/?igsh=x")
    assert (p.kind, p.key) == ("instagram", "ig-share:BAabc123")


def test_instagram_bare_share_link_parsed_as_share_key():
    """Newer app share links drop the /reel/ segment: instagram.com/share/<id>."""
    from app.sources import parse_source
    p = parse_source("https://www.instagram.com/share/BAabc123XY?igsh=x")
    assert (p.kind, p.key, p.url) == ("instagram", "ig-share:BAabc123XY", "https://www.instagram.com/share/BAabc123XY/")


def test_instagram_share_link_resolved_and_rekeyed(db_session, tmp_path):
    import httpx

    from app.pipeline.fetchers import InstagramFetcher

    seen = {}

    class Video:
        def download(self, url, dest, cookies):
            seen["url"] = url
            return DownloadResult(video_path=None, caption="c", raw={"id": "x"})

    def handler(req):
        if "/share/" in str(req.url):
            return httpx.Response(302, headers={"location": "https://www.instagram.com/reel/RealCode9/"})
        return httpx.Response(200, text="<html></html>")
    http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    r = Reel(kind="instagram", source_key="ig-share:BAabc123", url="https://www.instagram.com/share/reel/BAabc123/",
             status="queued", current_step="fetch"); db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, make_deps(tmp_path, fetchers={"instagram": InstagramFetcher(Video(), http)}))
    assert seen["url"] == "https://www.instagram.com/reel/RealCode9/"
    assert r.source_key == "ig:RealCode9" and r.url == "https://www.instagram.com/reel/RealCode9/"


class TikTokFake:
    def download(self, url, dest, cookies):
        return DownloadResult(video_path=None, caption="c", raw={
            "id": "7123456789012345678", "resolved_url": "https://www.tiktok.com/@a.b/video/7123456789012345678"})


def test_tiktok_short_link_rekeyed_to_video_id(db_session, tmp_path):
    r = Reel(kind="tiktok", source_key="tiktok-share:ZMh1", url="https://vm.tiktok.com/ZMh1/", status="queued",
             current_step="fetch"); db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, make_deps(tmp_path, fetchers={"tiktok": TikTokFake()}))
    assert r.source_key == "tiktok:7123456789012345678"
    assert r.url == "https://www.tiktok.com/@a.b/video/7123456789012345678"


def test_tiktok_rekey_skipped_when_video_already_saved(db_session, tmp_path):
    db_session.add(Reel(kind="tiktok", source_key="tiktok:7123456789012345678", url="u", status="ready"))
    r = Reel(kind="tiktok", source_key="tiktok-share:ZMh2", url="https://vm.tiktok.com/ZMh2/", status="queued",
             current_step="fetch"); db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, make_deps(tmp_path, fetchers={"tiktok": TikTokFake()}))
    assert r.source_key == "tiktok-share:ZMh2"
