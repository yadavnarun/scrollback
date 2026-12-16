import json
from pathlib import Path

import httpx
import pytest

from app.pipeline.fetch import DownloadFailed, DownloadResult
from app.pipeline.fetchers import BlueskyFetcher, HnFetcher, RedditFetcher, WebFetcher, XFetcher

FIX = Path(__file__).parent / "fixtures"
JPEG = b"\xff\xd8\xff\xe0fakejpeg"
ARTICLE = """<html><head><title>Why Rome Fell</title><meta property="og:image" content="https://img.example.com/rome.jpg">
<meta name="author" content="Mary Beard"></head><body><nav>menu</nav><article><h1>Why Rome Fell</h1>
<p>Rome did not fall in a day. Historians point to fiscal crisis, plague and political instability over centuries.</p>
<p>The Antonine Plague of 165 AD may have killed ten percent of the empire's population, shrinking the tax base.</p>
<p>Currency debasement under later emperors reduced the silver content of the denarius to almost nothing.</p>
</article><footer>footer</footer></body></html>"""


def client(routes: dict):
    def handler(req: httpx.Request):
        for prefix, resp in routes.items():
            if str(req.url).startswith(prefix):
                return resp(req) if callable(resp) else resp
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


class NoVideo:
    def __init__(self): self.calls = []
    def download(self, url, dest, cookies): self.calls.append(url); raise AssertionError("no video expected")


def test_x_text_post(tmp_path):
    data = json.loads((FIX / "x_text.json").read_text())
    f = XFetcher(client({"https://api.fxtwitter.com/status/20": httpx.Response(200, json=data)}))
    r = f.download("https://x.com/jack/status/20", tmp_path, None)
    assert r.body_text == "just setting up my twttr" and r.uploader_handle == "jack"
    assert r.video_path is None and r.image_paths == [] and r.like_count == data["tweet"]["likes"]


def test_x_post_with_photo_and_quote(tmp_path):
    data = {"code": 200, "tweet": {"id": "1", "text": "Look at this chart", "author": {"screen_name": "a", "name": "A"},
            "created_timestamp": 1700000000, "likes": 5, "views": 100, "replies": 1,
            "quote": {"text": "original claim", "author": {"screen_name": "b"}},
            "media": {"photos": [{"url": "https://pbs.twimg.com/media/x.jpg"}]}}}
    f = XFetcher(client({"https://api.fxtwitter.com/status/1": httpx.Response(200, json=data),
                         "https://pbs.twimg.com/media/x.jpg": httpx.Response(200, content=JPEG,
                                                                             headers={"content-type": "image/jpeg"})}))
    r = f.download("https://x.com/a/status/1", tmp_path, None)
    assert "Look at this chart" in r.body_text and "Quoting @b: original claim" in r.body_text
    assert len(r.image_paths) == 1 and r.image_paths[0].read_bytes() == JPEG


def test_x_missing_post(tmp_path):
    f = XFetcher(client({"https://api.fxtwitter.com/": httpx.Response(404, json={"code": 404})}))
    with pytest.raises(DownloadFailed, match="deleted or private"):
        f.download("https://x.com/a/status/9", tmp_path, None)


DID = "did:plc:abc123"
BSKY = "https://public.api.bsky.app/xrpc/"
RESOLVE = BSKY + "com.atproto.identity.resolveHandle"
THREAD = BSKY + "app.bsky.feed.getPostThread"
IMG = {"content-type": "image/jpeg"}


def _bsky_post(rkey: str, text: str, *, did: str = DID, handle: str = "alice.bsky.social", embed: dict | None = None,
               created: str = "2026-11-18T17:05:26.596Z", facets: list | None = None) -> dict:
    record = {"$type": "app.bsky.feed.post", "text": text, "createdAt": created}
    if facets:
        record["facets"] = facets
    post = {"uri": f"at://{did}/app.bsky.feed.post/{rkey}", "cid": "bafy" + rkey,
            "author": {"did": did, "handle": handle, "displayName": "Alice"}, "record": record,
            "likeCount": 12, "repostCount": 3, "replyCount": 4, "quoteCount": 1, "indexedAt": created}
    if embed:
        post["embed"] = embed
    return post


def _node(post: dict, replies: list[dict] | None = None) -> dict:
    return {"$type": "app.bsky.feed.defs#threadViewPost", "post": post, "replies": replies or []}


def _bsky_client(thread: dict | None, extra: dict | None = None, seen: list | None = None):
    def thread_route(req):
        if seen is not None:
            seen.append(str(req.url))
        return httpx.Response(200, json={"thread": thread}) if thread else httpx.Response(
            400, json={"error": "NotFound", "message": "Post not found"})
    return client({RESOLVE: httpx.Response(200, json={"did": DID}), THREAD: thread_route, **(extra or {})})


class FakeVideo:
    def __init__(self, fail: bool = False): self.calls, self.fail = [], fail

    def download(self, url, dest, cookies):
        self.calls.append(url)
        if self.fail:
            raise DownloadFailed("no video", detail="yt-dlp: boom")
        path = Path(dest) / "original.mp4"
        path.write_bytes(b"mp4")
        return DownloadResult(video_path=path)


def test_bluesky_text_post_with_self_thread_and_link_card(tmp_path):
    link = {"$type": "app.bsky.embed.external#view", "external": {
        "uri": "https://example.com/essay", "title": "The essay", "description": "Why it matters"}}
    first = _bsky_post("3aaa", "1/ Big thread about soil", facets=[{
        "index": {"byteStart": 20, "byteEnd": 24},
        "features": [{"$type": "app.bsky.richtext.facet#link", "uri": "https://soil.example.org/full-guide"}]}])
    other = _bsky_post("3zzz", "great thread!", did="did:plc:someone", handle="bob.bsky.social")
    second = _bsky_post("3bbb", "2/ Compost first", embed=link, created="2026-11-18T17:06:00Z")
    late = _bsky_post("3bbc", "2b/ a later aside", created="2026-11-18T18:00:00Z")
    third = _bsky_post("3ccc", "3/ Then mulch", created="2026-11-18T17:07:00Z")
    thread = _node(first, [_node(other), _node(late), _node(second, [_node(third)])])
    seen = []
    f = BlueskyFetcher(_bsky_client(thread, seen=seen), NoVideo())
    r = f.download("https://bsky.app/profile/alice.bsky.social/post/3aaa", tmp_path, None)
    assert f"uri=at%3A%2F%2F{DID.replace(':', '%3A')}%2Fapp.bsky.feed.post%2F3aaa" in seen[0]
    assert r.body_text.startswith("1/ Big thread about https://soil.example.org/full-guide")
    assert "2/ Compost first" in r.body_text and "3/ Then mulch" in r.body_text
    assert r.body_text.index("2/ Compost") < r.body_text.index("3/ Then")
    assert "great thread" not in r.body_text and "later aside" not in r.body_text
    assert "Link: The essay — Why it matters (https://example.com/essay)" in r.body_text
    assert r.uploader_handle == "alice.bsky.social" and r.uploader_name == "Alice"
    assert r.like_count == 12 and r.comment_count == 4 and r.video_path is None and r.image_paths == []
    assert r.posted_at.isoformat() == "2026-11-18T17:05:26.596000+00:00"
    assert r.raw["did"] == DID and r.raw["reposts"] == 3 and r.raw["thread_posts"] == 3


def test_bluesky_images_and_quote_with_media(tmp_path):
    embed = {"$type": "app.bsky.embed.recordWithMedia#view",
             "media": {"$type": "app.bsky.embed.images#view", "images": [
                 {"fullsize": "https://cdn.bsky.app/img/feed_fullsize/plain/a.jpg", "thumb": "x", "alt": "A chart"},
                 {"fullsize": "https://cdn.bsky.app/img/feed_fullsize/plain/b.jpg", "thumb": "y", "alt": ""}]},
             "record": {"record": {"$type": "app.bsky.embed.record#viewRecord", "author": {"handle": "carol.bsky.social"},
                                   "value": {"text": "the original claim"}}}}
    post = _bsky_post("3img", "Look at this", did="did:plc:zzz", embed=embed)
    f = BlueskyFetcher(_bsky_client(_node(post), {
        "https://cdn.bsky.app/img/feed_fullsize/plain/a.jpg": httpx.Response(200, content=JPEG, headers=IMG),
        "https://cdn.bsky.app/img/feed_fullsize/plain/b.jpg": httpx.Response(200, content=JPEG, headers=IMG)}), NoVideo())
    r = f.download("https://bsky.app/profile/did:plc:zzz/post/3img", tmp_path, None)
    assert "Look at this" in r.body_text and "[Image: A chart]" in r.body_text
    assert "Quoting @carol.bsky.social: the original claim" in r.body_text
    assert [p.name for p in r.image_paths] == ["image_0.jpg", "image_1.jpg"]


def test_bluesky_did_link_skips_handle_lookup(tmp_path):
    post = _bsky_post("3did", "hi")
    calls = []

    def resolve(req):
        calls.append(req)
        return httpx.Response(500)
    f = BlueskyFetcher(_bsky_client(_node(post), {RESOLVE: resolve}), NoVideo())
    assert f.download(f"https://bsky.app/profile/{DID}/post/3did", tmp_path, None).body_text == "hi"
    assert calls == []


def test_bluesky_video_uses_downloader_and_keeps_thumbnail(tmp_path):
    embed = {"$type": "app.bsky.embed.video#view", "playlist": "https://video.bsky.app/watch/x/playlist.m3u8",
             "thumbnail": "https://video.bsky.app/watch/x/thumbnail.jpg", "alt": "A cat jumps"}
    post = _bsky_post("3vid", "watch this", embed=embed)
    video = FakeVideo()
    f = BlueskyFetcher(_bsky_client(_node(post), {
        "https://video.bsky.app/watch/x/thumbnail.jpg": httpx.Response(200, content=JPEG, headers=IMG)}), video)
    r = f.download("https://bsky.app/profile/alice.bsky.social/post/3vid", tmp_path, None)
    assert video.calls == [f"https://bsky.app/profile/{DID}/post/3vid"]
    assert r.video_path == tmp_path / "original.mp4" and len(r.image_paths) == 1
    assert "[Video: A cat jumps]" in r.body_text


def test_bluesky_video_failure_falls_back_to_thumbnail(tmp_path):
    embed = {"$type": "app.bsky.embed.video#view", "playlist": "https://video.bsky.app/watch/x/playlist.m3u8",
             "thumbnail": "https://video.bsky.app/watch/x/thumbnail.jpg"}
    f = BlueskyFetcher(_bsky_client(_node(_bsky_post("3vid", "watch", embed=embed)), {
        "https://video.bsky.app/watch/x/thumbnail.jpg": httpx.Response(200, content=JPEG, headers=IMG)}),
        FakeVideo(fail=True))
    r = f.download("https://bsky.app/profile/alice.bsky.social/post/3vid", tmp_path, None)
    assert r.video_path is None and len(r.image_paths) == 1 and r.body_text == "watch"


def test_bluesky_quote_of_deleted_post(tmp_path):
    embed = {"$type": "app.bsky.embed.record#view",
             "record": {"$type": "app.bsky.embed.record#viewNotFound", "uri": "at://x", "notFound": True}}
    f = BlueskyFetcher(_bsky_client(_node(_bsky_post("3q", "lol", embed=embed))), NoVideo())
    r = f.download("https://bsky.app/profile/alice.bsky.social/post/3q", tmp_path, None)
    assert "no longer available" in r.body_text


def test_bluesky_deleted_post(tmp_path):
    f = BlueskyFetcher(_bsky_client(None), NoVideo())
    with pytest.raises(DownloadFailed, match="deleted or private"):
        f.download("https://bsky.app/profile/alice.bsky.social/post/3gone", tmp_path, None)


def test_bluesky_blocked_post(tmp_path):
    thread = {"$type": "app.bsky.feed.defs#blockedPost", "uri": "at://x", "blocked": True}
    f = BlueskyFetcher(_bsky_client(thread), NoVideo())
    with pytest.raises(DownloadFailed, match="blocked"):
        f.download("https://bsky.app/profile/alice.bsky.social/post/3b", tmp_path, None)


def test_bluesky_unknown_handle(tmp_path):
    f = BlueskyFetcher(client({RESOLVE: httpx.Response(400, json={"error": "InvalidRequest",
                                                                  "message": "Unable to resolve handle"})}), NoVideo())
    with pytest.raises(DownloadFailed, match="Couldn't find the Bluesky account @gone.bsky.social"):
        f.download("https://bsky.app/profile/gone.bsky.social/post/3x", tmp_path, None)


def test_bluesky_network_error(tmp_path):
    def boom(req):
        raise httpx.ConnectError("Connection refused", request=req)
    f = BlueskyFetcher(client({RESOLVE: boom}), NoVideo())
    with pytest.raises(DownloadFailed, match="Couldn't connect to Bluesky"):
        f.download("https://bsky.app/profile/alice.bsky.social/post/3x", tmp_path, None)


def test_bluesky_busy_is_temporary(tmp_path):
    from app.pipeline.fetch import TemporaryFailure

    f = BlueskyFetcher(client({RESOLVE: httpx.Response(200, json={"did": DID}), THREAD: httpx.Response(503)}), NoVideo())
    with pytest.raises(TemporaryFailure):
        f.download("https://bsky.app/profile/alice.bsky.social/post/3x", tmp_path, None)


def _reddit_listing(post: dict, comments: list[dict]):
    return [{"data": {"children": [{"kind": "t3", "data": post}]}},
            {"data": {"children": [{"kind": "t1", "data": c} for c in comments] + [{"kind": "more", "data": {}}]}}]


REDDIT_TOKEN = {"https://www.reddit.com/api/v1/access_token": httpx.Response(200, json={"access_token": "tok"})}


def test_reddit_self_post_with_comments(tmp_path):
    post = {"id": "abc", "title": "Why did Rome fall?", "selftext": "Asking for a friend.", "author": "q_user",
            "subreddit": "AskHistorians", "score": 42, "num_comments": 2, "is_self": True, "created_utc": 1700000000}
    comments = [{"body": "Plague and debasement.", "author": "historian", "score": 99, "stickied": False},
                {"body": "Mod note", "author": "mod", "score": 1, "stickied": True}]
    seen = {}

    def api(req):
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json=_reddit_listing(post, comments))

    f = RedditFetcher(client(REDDIT_TOKEN | {"https://oauth.reddit.com/comments/abc": api}), "id", "secret", NoVideo(), None)
    r = f.download("https://www.reddit.com/r/AskHistorians/comments/abc/", tmp_path, None)
    assert seen["auth"] == "Bearer tok"
    assert r.title == "Why did Rome fall?" and r.uploader_handle == "q_user"
    assert "Asking for a friend." in r.body_text and "Plague and debasement." in r.body_text
    assert "Mod note" not in r.body_text and r.like_count == 42


def test_reddit_gallery_images(tmp_path):
    post = {"id": "g1", "title": "Charts", "selftext": "", "author": "u", "subreddit": "s", "is_self": False,
            "is_gallery": True, "url": "https://www.reddit.com/gallery/g1",
            "gallery_data": {"items": [{"media_id": "m1"}]},
            "media_metadata": {"m1": {"s": {"u": "https://preview.redd.it/m1.jpg?width=1&amp;s=x"}}}}
    f = RedditFetcher(client(REDDIT_TOKEN | {
        "https://oauth.reddit.com/comments/g1": httpx.Response(200, json=_reddit_listing(post, [])),
        "https://preview.redd.it/m1.jpg": httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})}),
        "id", "secret", NoVideo(), None)
    r = f.download("https://www.reddit.com/r/s/comments/g1/", tmp_path, None)
    assert len(r.image_paths) == 1


def test_reddit_link_post_fetches_article(tmp_path):
    post = {"id": "l1", "title": "Great read", "selftext": "", "author": "u", "subreddit": "history", "is_self": False,
            "url": "https://example.com/rome"}
    http = client(REDDIT_TOKEN | {
        "https://oauth.reddit.com/comments/l1": httpx.Response(200, json=_reddit_listing(post, [])),
        "https://example.com/rome": httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html"})})
    r = RedditFetcher(http, "id", "secret", NoVideo(), WebFetcher(http)).download(
        "https://www.reddit.com/r/history/comments/l1/", tmp_path, None)
    assert "Antonine Plague" in r.body_text


def test_reddit_without_keys_explains(tmp_path):
    with pytest.raises(DownloadFailed, match="Reddit app"):
        RedditFetcher(client({}), None, None, NoVideo(), None).download(
            "https://www.reddit.com/r/s/comments/abc/", tmp_path, None)


def test_hn_story_with_link_and_comments(tmp_path):
    data = json.loads((FIX / "hn_story.json").read_text())
    dropbox = "<html><head><title>Dropbox</title></head><body><article><p>" + "Dropbox syncs your files across computers automatically. " * 5 + "</p></article></body></html>"
    http = client({"https://hn.algolia.com/api/v1/items/8863": httpx.Response(200, json=data),
                   "http://www.getdropbox.com/": httpx.Response(200, text=dropbox, headers={"content-type": "text/html"})})
    r = HnFetcher(http, WebFetcher(http)).download("https://news.ycombinator.com/item?id=8863", tmp_path, None)
    assert r.title.startswith("My YC app: Dropbox") and r.uploader_handle == "dhouston"
    assert "Dropbox syncs your files" in r.body_text and "Top comments" in r.body_text
    assert r.like_count == 104


def test_web_article(tmp_path):
    http = client({"https://example.com/rome": httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html"}),
                   "https://img.example.com/rome.jpg": httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})})
    r = WebFetcher(http).download("https://example.com/rome", tmp_path, None)
    assert r.title == "Why Rome Fell" and "Antonine Plague" in r.body_text and "menu" not in r.body_text
    assert len(r.image_paths) == 1


def test_web_empty_page_fails(tmp_path):
    http = client({"https://example.com/app": httpx.Response(200, text="<html><body><div id=root></div></body></html>",
                                                             headers={"content-type": "text/html"})})
    with pytest.raises(DownloadFailed, match="builds its text with JavaScript"):
        WebFetcher(http).download("https://example.com/app", tmp_path, None)


def test_web_direct_image(tmp_path):
    http = client({"https://example.com/pic.jpg": httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})})
    r = WebFetcher(http).download("https://example.com/pic.jpg", tmp_path, None)
    assert r.body_text == "" and len(r.image_paths) == 1


def test_web_http_error(tmp_path):
    with pytest.raises(DownloadFailed, match="taken down") as e:
        WebFetcher(client({})).download("https://example.com/missing", tmp_path, None)
    assert e.value.detail == "HTTP 404"  # technical detail kept aside, not in the owner-facing message


def test_web_dns_failure_is_plain_words(tmp_path):
    def boom(request):
        raise httpx.ConnectError("[Errno 8] nodename nor servname provided, or not known", request=request)

    http = httpx.Client(transport=httpx.MockTransport(boom))
    with pytest.raises(DownloadFailed) as e:
        WebFetcher(http).download("https://no-such-host.invalid/x", tmp_path, None)
    assert str(e.value) == "That website couldn't be found — check the link."
    assert "Errno 8" in e.value.detail
