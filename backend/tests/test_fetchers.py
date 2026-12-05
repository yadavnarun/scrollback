import json
from pathlib import Path

import httpx
import pytest

from app.pipeline.fetch import DownloadFailed
from app.pipeline.fetchers import HnFetcher, RedditFetcher, WebFetcher, XFetcher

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
