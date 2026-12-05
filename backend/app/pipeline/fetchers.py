"""Fetchers for non-Instagram sources. Each returns a DownloadResult (text, images, optional video)."""
import html
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from app.pipeline.fetch import Downloader, DownloadFailed, DownloadResult, TemporaryFailure, unreachable

TEMPORARY_STATUS = {408, 425, 429, 500, 502, 503, 504}

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
API_UA = "scrollback/0.1 (personal knowledge app)"
HONEST_UA = "Scrollback/0.1 (+https://github.com/yadavnarun/scrollback; saving a link for its owner)"
MAX_IMAGES = 8
MAX_ARTICLE_CHARS = 60_000
MAX_PAGE_BYTES = 8 * 1024 * 1024
IMG_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def default_http() -> httpx.Client:
    return httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30, connect=10), headers={"User-Agent": UA})


def _ts(value) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc) if value else None
    except (TypeError, ValueError):
        return None


def _strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"<(br|/p|p)[^>]*>", "\n", s, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def save_image(http: httpx.Client, url: str, dest_dir: Path, name: str) -> Path | None:
    try:
        r = http.get(url)
    except httpx.HTTPError:
        return None
    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
    if r.status_code != 200 or ctype not in IMG_EXT:
        return None
    path = Path(dest_dir) / f"{name}{IMG_EXT[ctype]}"
    path.write_bytes(r.content)
    return path


def save_video(http: httpx.Client, url: str, dest: Path) -> Path | None:
    try:
        with http.stream("GET", url) as r:
            if r.status_code != 200:
                return None
            with open(dest, "wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
    except httpx.HTTPError:
        return None
    return dest


class WebFetcher:
    def __init__(self, http: httpx.Client | None = None):
        self.http = http or default_http()

    def _get(self, url: str) -> httpx.Response:
        """GET as a browser; if the site refuses that (bot walls like Anubis block unverified "browsers"), retry with an
        honest bot identity, then as a link-preview crawler."""
        last: DownloadFailed | None = None
        for ua in (UA, HONEST_UA, CRAWLER_UA):
            try:
                return self._get_as(url, ua)
            except DownloadFailed as e:
                if e.detail not in ("HTTP 401", "HTTP 403", "HTTP 406"):
                    raise
                last = e
        assert last is not None
        raise last

    def _get_as(self, url: str, ua: str) -> httpx.Response:
        """GET with a size cap, checked before and while reading the body."""
        try:
            with self.http.stream("GET", url, headers={"User-Agent": ua}) as r:
                if r.status_code in TEMPORARY_STATUS:
                    raise TemporaryFailure("The website is busy right now.", detail=f"HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise DownloadFailed("That page couldn't be opened — it may have moved or been taken down."
                                         if r.status_code in (404, 410) else
                                         "The website refused to show that page (it may need a login).",
                                         detail=f"HTTP {r.status_code}")
                if int(r.headers.get("content-length") or 0) > MAX_PAGE_BYTES:
                    raise DownloadFailed("The page is too large to save.")
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_PAGE_BYTES:
                        raise DownloadFailed("The page is too large to save.")
                headers = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length",
                                                                                "transfer-encoding")}
                resp = httpx.Response(r.status_code, headers=headers, content=bytes(body), request=r.request)
                resp.url_final = r.url  # type: ignore[attr-defined]
                return resp
        except httpx.TimeoutException as e:
            raise TemporaryFailure("The site took too long to respond.") from e
        except httpx.HTTPError as e:
            raise unreachable(e) from e

    def extract(self, url: str) -> tuple[str | None, str, str | None, datetime | None, str | None]:
        """(title, text, author, date, lead_image_url) for an article page."""
        import trafilatura

        r = self._get(url)
        final_url = str(getattr(r, "url_final", r.request.url))
        doc = trafilatura.bare_extraction(r.text, url=final_url, include_comments=False, include_tables=True,
                                          with_metadata=True)
        if doc is None:
            return None, "", None, None, None
        d = doc.as_dict() if hasattr(doc, "as_dict") else dict(doc)
        date = None
        if d.get("date"):
            try:
                date = datetime.fromisoformat(d["date"]).replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        image = d.get("image")
        return d.get("title"), (d.get("text") or "").strip(), d.get("author"), date, (urljoin(final_url, image) if image else None)

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        head = self._get(url)
        ctype = head.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype in IMG_EXT:
            path = Path(dest_dir) / f"image_0{IMG_EXT[ctype]}"
            path.write_bytes(head.content)
            return DownloadResult(video_path=None, body_text="", image_paths=[path], raw={"url": url})
        if ctype and "html" not in ctype and "xml" not in ctype and "text" not in ctype:
            raise DownloadFailed(f"Can't read {ctype} files yet — only web pages and images.")
        title, text, author, date, image = self.extract(url)
        if len(text) < 80:
            raise DownloadFailed("Couldn't read this page's text (it may need JavaScript or a login).")
        images = [p for p in [save_image(self.http, image, dest_dir, "image_0")] if p] if image else []
        return DownloadResult(video_path=None, title=title, body_text=text[:MAX_ARTICLE_CHARS], image_paths=images,
                              uploader_handle=urlsplit(url).hostname.removeprefix("www.") if urlsplit(url).hostname else None,
                              uploader_name=author, posted_at=date, raw={"url": url, "title": title, "author": author})


def _article_section(web: "WebFetcher | None", url: str | None) -> str:
    if not web or not url:
        return ""
    try:
        title, text, *_ = web.extract(url)
    except DownloadFailed:
        return ""
    if len(text) < 80:
        return ""
    return f"\n\nLinked article ({title or url}):\n{text[:MAX_ARTICLE_CHARS]}"


class XFetcher:
    """X/Twitter via the public fxtwitter JSON API (X itself requires a login)."""

    def __init__(self, http: httpx.Client | None = None):
        self.http = http or default_http()

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        post_id = url.rstrip("/").rsplit("/", 1)[-1]
        try:
            r = self.http.get(f"https://api.fxtwitter.com/status/{post_id}", headers={"User-Agent": API_UA})
        except httpx.HTTPError as e:
            raise unreachable(e, "X") from e
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        tweet = data.get("tweet")
        if r.status_code != 200 or not tweet:
            raise DownloadFailed("Couldn't load this post — it may be deleted or private.")
        text = (tweet.get("raw_text") or {}).get("text") or tweet.get("text") or ""
        if (q := tweet.get("quote")):
            text += f"\n\nQuoting @{(q.get('author') or {}).get('screen_name', '?')}: {q.get('text', '')}"
        if (article := tweet.get("article")) and isinstance(article, dict):
            text += "\n\n" + "\n".join(str(v) for v in (article.get("title"), article.get("preview_text")) if v)
        media = tweet.get("media") or {}
        images = []
        for i, p in enumerate((media.get("photos") or [])[:MAX_IMAGES]):
            if (saved := save_image(self.http, p.get("url", ""), dest_dir, f"image_{i}")):
                images.append(saved)
        video = None
        videos = media.get("videos") or []
        if videos and videos[0].get("url"):
            video = save_video(self.http, videos[0]["url"], Path(dest_dir) / "original.mp4")
            if not images and videos[0].get("thumbnail_url"):
                if (thumb := save_image(self.http, videos[0]["thumbnail_url"], dest_dir, "image_0")):
                    images.append(thumb)
        author = tweet.get("author") or {}
        return DownloadResult(
            video_path=video, body_text=text.strip(), image_paths=images, uploader_handle=author.get("screen_name"),
            uploader_name=author.get("name"), posted_at=_ts(tweet.get("created_timestamp")),
            view_count=tweet.get("views"), like_count=tweet.get("likes"), comment_count=tweet.get("replies"),
            raw={k: tweet.get(k) for k in ("id", "url", "lang", "likes", "retweets", "replies", "views", "created_at")},
        )


class RedditFetcher:
    """Reddit via its official API with an app-only token (anonymous JSON is blocked on many networks)."""

    def __init__(self, http: httpx.Client | None, client_id: str | None, client_secret: str | None,
                 video: Downloader | None, web: WebFetcher | None):
        self.http = http or default_http()
        self.client_id, self.client_secret, self.video, self.web = client_id, client_secret, video, web
        self._token: str | None = None

    def _auth(self) -> str:
        if not (self.client_id and self.client_secret):
            raise DownloadFailed("Saving Reddit posts needs a free Reddit app key on your Mac — Settings › Reddit "
                                 "shows how to add one. Then tap Retry.", detail="REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET not set")
        if self._token is None:
            r = self.http.post("https://www.reddit.com/api/v1/access_token", data={"grant_type": "client_credentials"},
                               auth=(self.client_id, self.client_secret), headers={"User-Agent": API_UA})
            if r.status_code != 200 or "access_token" not in r.text:
                raise DownloadFailed("Reddit didn't accept your Reddit app key — check it (Settings › Reddit), then "
                                     "tap Retry.", detail=f"token HTTP {r.status_code}; check REDDIT_CLIENT_ID/SECRET")
            self._token = r.json()["access_token"]
        return self._token

    def _post_id(self, url: str) -> str:
        if (m := re.search(r"/comments/([a-z0-9]+)", url)):
            return m.group(1)
        if "/s/" in url:  # share link: follow the redirect to the real post URL
            try:
                r = self.http.get(url)
                for hop in [*r.history, r]:
                    if (m := re.search(r"/comments/([a-z0-9]+)", str(hop.headers.get("location") or hop.url))):
                        return m.group(1)
            except httpx.HTTPError:
                pass
        raise DownloadFailed("Couldn't work out which Reddit post this is.")

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        token = self._auth()
        pid = self._post_id(url)
        r = self.http.get(f"https://oauth.reddit.com/comments/{pid}", params={"limit": 15, "depth": 1, "sort": "top",
                                                                               "raw_json": 1},
                          headers={"Authorization": f"Bearer {token}", "User-Agent": API_UA})
        if r.status_code != 200:
            raise DownloadFailed("Couldn't load this Reddit post — it may be deleted or private.",
                                 detail=f"HTTP {r.status_code}")
        listing = r.json()
        post = listing[0]["data"]["children"][0]["data"]
        comments = [c["data"] for c in listing[1]["data"]["children"]
                    if c.get("kind") == "t1" and not c["data"].get("stickied") and c["data"].get("body")][:10]
        body = f"r/{post.get('subreddit')} — {post.get('title', '')}\n\n{post.get('selftext') or ''}".strip()
        if comments:
            body += "\n\nTop comments:\n" + "\n\n".join(f"- u/{c.get('author')} ({c.get('score', 0)} points): {c['body']}"
                                                        for c in comments)
        images: list[Path] = []
        if post.get("is_gallery"):
            for i, item in enumerate((post.get("gallery_data") or {}).get("items", [])[:MAX_IMAGES]):
                meta = (post.get("media_metadata") or {}).get(item.get("media_id"), {})
                src = html.unescape(((meta.get("s") or {}).get("u") or (meta.get("s") or {}).get("gif") or ""))
                if src and (saved := save_image(self.http, src, dest_dir, f"image_{i}")):
                    images.append(saved)
        elif post.get("post_hint") == "image" and post.get("url"):
            if (saved := save_image(self.http, post["url"], dest_dir, "image_0")):
                images.append(saved)
        video = self._video(post, dest_dir)
        link = post.get("url")
        if not post.get("is_self") and link and not video and not images and "reddit.com" not in link and "redd.it" not in link:
            body += _article_section(self.web, link)
        return DownloadResult(
            video_path=video, title=post.get("title"), body_text=body, image_paths=images,
            uploader_handle=post.get("author"), posted_at=_ts(post.get("created_utc")),
            like_count=post.get("score"), comment_count=post.get("num_comments"),
            raw={k: post.get(k) for k in ("id", "subreddit", "permalink", "url", "score", "num_comments", "created_utc")},
        )

    def _video(self, post: dict, dest_dir: Path) -> Path | None:
        rv = ((post.get("secure_media") or post.get("media") or {}) or {}).get("reddit_video") or {}
        src = rv.get("fallback_url")
        if not src:
            return None
        src = src.split("?")[0]
        v = save_video(self.http, src, Path(dest_dir) / "video_only.mp4")
        if v is None:
            return None
        base = src.rsplit("/", 1)[0]
        for name in ("DASH_AUDIO_128.mp4", "DASH_AUDIO_64.mp4", "DASH_audio.mp4", "audio"):
            a = save_video(self.http, f"{base}/{name}", Path(dest_dir) / "audio_only.mp4")
            if a and a.stat().st_size > 1000:
                out = Path(dest_dir) / "original.mp4"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(v), "-i", str(a), "-c", "copy",
                                str(out)], check=True)
                v.unlink(); a.unlink()
                return out
        out = Path(dest_dir) / "original.mp4"
        shutil.move(v, out)
        return out


class HnFetcher:
    def __init__(self, http: httpx.Client | None = None, web: WebFetcher | None = None):
        self.http = http or default_http()
        self.web = web

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        item_id = re.search(r"id=(\d+)", url).group(1)
        try:
            r = self.http.get(f"https://hn.algolia.com/api/v1/items/{item_id}", headers={"User-Agent": API_UA})
        except httpx.HTTPError as e:
            raise unreachable(e, "Hacker News") from e
        if r.status_code != 200:
            raise DownloadFailed("Couldn't load this Hacker News item — it may have been deleted. Tap Retry later.",
                                 detail=f"HTTP {r.status_code}")
        d = r.json()
        title = d.get("title") or _strip_html(d.get("text"))[:100]
        body = f"{title}\n\n{_strip_html(d.get('text'))}".strip()
        comments = [c for c in d.get("children") or [] if c.get("text") and c.get("author")][:12]
        body += _article_section(self.web, d.get("url"))
        if comments:
            body += "\n\nTop comments:\n" + "\n\n".join(f"- {c['author']}: {_strip_html(c['text'])[:1500]}" for c in comments)
        return DownloadResult(
            video_path=None, title=title, body_text=body, uploader_handle=d.get("author"),
            posted_at=_ts(d.get("created_at_i")), like_count=d.get("points"), comment_count=len(d.get("children") or []),
            raw={"id": d.get("id"), "url": d.get("url"), "points": d.get("points"), "type": d.get("type")},
        )


class ImageNoop:
    """Uploaded images are already stored; nothing to fetch."""

    def download(self, url, dest_dir, cookies) -> DownloadResult:
        return DownloadResult(video_path=None)


CRAWLER_UA = "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)"
_OG = re.compile(r'<meta\s+(?:property|name)="og:(\w+)"\s+content="([^"]*)"', re.I)
_IG_DESC = re.compile(r"^\s*([\d.,]+[KMB]?)\s+likes?,\s*([\d.,]+[KMB]?)\s+comments?\s*-\s*([\w.]+)\s+on\s+([^:]+):\s*(.*)$", re.S)


def parse_compact(s: str) -> int | None:
    m = re.fullmatch(r"([\d.,]+)([KMB]?)", (s or "").strip(), re.I)
    if not m:
        return None
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return int(round(n * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[m.group(2).upper()]))


class InstagramFetcher:
    """Video via yt-dlp; if Instagram blocks it, fall back to the public link preview (caption + cover)."""

    def __init__(self, video: Downloader, http: httpx.Client | None = None):
        self.video, self.http = video, http or default_http()

    def _resolve_share(self, url: str) -> str:
        """/share/reel/<id>/ redirects to /reel/<code>/ — follow it so download and dedupe use the real code."""
        try:
            r = self.http.get(url, headers={"User-Agent": CRAWLER_UA}, follow_redirects=True)
            for hop in [*r.history, r]:
                target = str(hop.headers.get("location") or hop.url)
                if (m := re.search(r"instagram\.com/(?:reel|reels|p)/([A-Za-z0-9_-]+)", target)):
                    return f"https://www.instagram.com/reel/{m.group(1)}/"
        except Exception:  # noqa: BLE001 — fall back to the original link
            pass
        return url

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        if "/share/" in url:
            url = self._resolve_share(url)
        try:
            result = self.video.download(url, dest_dir, cookies)
            result.raw = {**(result.raw or {}), "resolved_url": url}
            return result
        except TemporaryFailure:
            raise
        except DownloadFailed as original:
            preview = self._preview(url, dest_dir)
            if preview is None:
                raise original
            preview.raw["resolved_url"] = url
            return preview

    def _preview(self, url: str, dest_dir: Path) -> DownloadResult | None:
        try:
            r = self.http.get(url, headers={"User-Agent": CRAWLER_UA}, follow_redirects=True)
        except Exception:  # noqa: BLE001 — the preview is best-effort; the original error is reported instead
            return None
        og = {k.lower(): html.unescape(v) for k, v in _OG.findall(r.text or "")}
        desc = og.get("description", "")
        if not desc and not og.get("image"):
            return None
        m = _IG_DESC.match(desc)
        if r.status_code != 200 or not m:
            return None  # login wall or generic page — not this post's preview
        likes, comments, handle = parse_compact(m.group(1)), parse_compact(m.group(2)), m.group(3)
        caption = m.group(5).strip().strip('"').strip("“”").strip()
        images = [p for p in [save_image(self.http, og["image"], dest_dir, "image_0")] if p] if og.get("image") else []
        return DownloadResult(video_path=None, caption=caption or None, image_paths=images, uploader_handle=handle,
                              like_count=likes, comment_count=comments,
                              raw={"preview_only": True, "og_title": og.get("title"), "url": url})
