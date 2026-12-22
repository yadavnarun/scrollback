"""Fetchers for non-Instagram sources. Each returns a DownloadResult (text, images, optional video)."""
import html
import logging
import re
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from app.pipeline.comments import clean
from app.pipeline.fetch import (Downloader, DownloadFailed, DownloadResult, NoVideo, TemporaryFailure, result_from_info,
                                unreachable)

TEMPORARY_STATUS = {408, 425, 429, 500, 502, 503, 504}

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
API_UA = "scrollback/0.1 (personal knowledge app)"
HONEST_UA = "Scrollback/0.1 (+https://github.com/yadavnarun/scrollback; saving a link for its owner)"
MAX_IMAGES = 8
MAX_ARTICLE_CHARS = 60_000
MAX_PAGE_BYTES = 8 * 1024 * 1024
log = logging.getLogger("scrollback.fetchers")
IMG_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def default_http() -> httpx.Client:
    """The client for saved links: refuses private/local addresses on every hop (app.net)."""
    from app.net import guarded_client

    return guarded_client(follow_redirects=True, timeout=httpx.Timeout(30, connect=10), headers={"User-Agent": UA})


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


def _stream_to(r: httpx.Response, dest: Path, limit: int) -> bool:
    """Write the body to `dest`, giving up (and removing it) past `limit` bytes — these URLs come from the saved page
    or post, so a huge or endless "image" must not fill the disk or the worker's memory."""
    if int(r.headers.get("content-length") or 0) > limit:
        return False
    size = 0
    with open(dest, "wb") as f:
        for chunk in r.iter_bytes():
            size += len(chunk)
            if size > limit:
                break
            f.write(chunk)
    if size > limit:
        dest.unlink(missing_ok=True)
        return False
    return True


def save_image(http: httpx.Client, url: str, dest_dir: Path, name: str) -> Path | None:
    try:
        with http.stream("GET", url) as r:
            ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if r.status_code != 200 or ctype not in IMG_EXT:
                return None
            path = Path(dest_dir) / f"{name}{IMG_EXT[ctype]}"
            return path if _stream_to(r, path, MAX_IMAGE_BYTES) else None
    except httpx.HTTPError:
        return None


def save_video(http: httpx.Client, url: str, dest: Path, limit: int | None = None) -> Path | None:
    try:
        with http.stream("GET", url) as r:
            if r.status_code != 200:
                return None
            return dest if _stream_to(r, dest, limit or MAX_VIDEO_BYTES) else None
    except httpx.HTTPError:
        Path(dest).unlink(missing_ok=True)
        return None


_FILENAME = re.compile(r"filename\*\s*=\s*(?:UTF-8|utf-8)?'[^']*'([^;]+)|filename\s*=\s*\"?([^\";]+)\"?", re.I)
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_VIDEO_BYTES = 1024 * 1024 * 1024  # a post's video (X, Reddit): far beyond any real one
THIN_CHARS = 80
_JS_HINTS = ("enable javascript", "requires javascript", "need javascript", "javascript is required",
             "javascript is disabled", "turn on javascript", "javascript to run this app", "please enable js")
_LOGIN_HINTS = ("sign in to continue", "log in to continue", "login to continue", "sign in to view", "log in to view",
                "you must be logged in", "please log in", "please sign in", "members only")
_PAYWALL_HINTS = ("subscribe to continue", "subscribe to read", "subscriber-only", "subscribers only", "already a subscriber",
                  "to continue reading", "this article is for subscribers", "paywall", "unlock this article")
_APP_ROOT = re.compile(r"<(div|main)[^>]+id=[\"']?(root|app|__next|__nuxt|svelte|main-app)[\"']?[^>]*>\s*</\1>", re.I)


def filename_from(response: httpx.Response | None, url: str) -> str | None:
    """The file's name: Content-Disposition first, else the last part of the URL path."""
    from urllib.parse import unquote

    cd = response.headers.get("content-disposition", "") if response is not None else ""
    if (m := _FILENAME.search(cd)):
        return unquote((m.group(1) or m.group(2) or "").strip()) or None
    last = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    return last or None


def thin_page_reason(page: str) -> str | None:
    """Why a page gave (almost) no article text: "login", "paywall", "js" or None (unknown)."""
    low = (page or "").lower()
    if any(h in low for h in _PAYWALL_HINTS):
        return "paywall"
    if any(h in low for h in _LOGIN_HINTS) or re.search(r"<input[^>]+type=[\"']?password", low):
        return "login"
    scripts = low.count("<script")
    if any(h in low for h in _JS_HINTS) or _APP_ROOT.search(page or "") or (scripts >= 3 and "<noscript" in low) \
            or scripts >= 8:
        return "js"
    return None


RENDER_HELP = "uv sync --extra render && uv run playwright install chromium"


def playwright_available() -> bool:
    import importlib.util

    return importlib.util.find_spec("playwright") is not None


def render_page(url: str, timeout_s: int = 30) -> tuple[str, str]:
    """(html, final_url) of a page after its JavaScript ran, in headless Chromium (the optional [render] extra).
    Runs in its own thread: Playwright's sync API refuses to run where an asyncio loop is running."""
    from concurrent.futures import ThreadPoolExecutor

    def run() -> tuple[str, str]:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=UA)
                from urllib.parse import urlsplit

                from app.net import is_public_host, private_urls_allowed

                if not private_urls_allowed():  # the page's own requests and redirects too (app.net)
                    page.route("**/*", lambda route: route.continue_()
                               if is_public_host(urlsplit(route.request.url).hostname or "") else route.abort())
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_s * 1000)
                try:
                    page.wait_for_load_state("networkidle", timeout=min(15, timeout_s) * 1000)
                except Exception:  # noqa: BLE001 — busy pages never go idle; take what rendered
                    pass
                return page.content(), page.url
            finally:
                browser.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(run).result(timeout=timeout_s + 30)


class WebFetcher:
    """Any link: routes by what the server actually sends. HTML → article text (trafilatura, optionally after
    rendering JavaScript); PDF/Office/EPUB/text… → app.pipeline.documents; images → the image path; audio/video files →
    the media + transcription pipeline. Hosts with clean public APIs (GitHub, arXiv, Wikipedia, …) are read through
    app.pipeline.hosts first."""

    def __init__(self, http: httpx.Client | None = None, options=None):
        self.http = http or default_http()
        self.options = options  # pipeline.steps.fetch (app.pipeline.registry.FetchOptions); None = defaults

    def configure(self, options) -> None:
        self.options = options

    def opt(self, name: str, default):
        return getattr(self.options, name, default) if self.options is not None else default

    # -- HTTP ------------------------------------------------------------------------------------------------------
    @contextmanager
    def _open(self, url: str, headers: dict | None = None):
        """A streaming GET whose status is OK, as a browser; if the site refuses that (bot walls like Anubis block
        unverified "browsers"), again with an honest bot identity, then as a link-preview crawler."""
        last: DownloadFailed | None = None
        for ua in (UA, HONEST_UA, CRAWLER_UA):
            try:
                cm = self.http.stream("GET", url, headers={"User-Agent": ua, **(headers or {})})
                r = cm.__enter__()
            except httpx.TimeoutException as e:
                raise TemporaryFailure("The site took too long to respond.") from e
            except httpx.HTTPError as e:
                raise unreachable(e) from e
            try:
                self._check_status(r)
            except DownloadFailed as e:
                cm.__exit__(None, None, None)
                if e.detail in ("HTTP 401", "HTTP 403", "HTTP 406"):
                    last = e
                    continue
                raise
            try:
                yield r
            except httpx.TimeoutException as e:
                raise TemporaryFailure("The site took too long to respond.") from e
            except httpx.HTTPError as e:
                raise unreachable(e) from e
            finally:
                cm.__exit__(None, None, None)
            return
        assert last is not None
        raise last

    @staticmethod
    def _check_status(r: httpx.Response) -> None:
        if r.status_code in TEMPORARY_STATUS:
            raise TemporaryFailure("The website is busy right now.", detail=f"HTTP {r.status_code}")
        if r.status_code >= 400:
            raise DownloadFailed("That page couldn't be opened — it may have moved or been taken down."
                                 if r.status_code in (404, 410) else
                                 "The website refused to show that page (it may need a login).",
                                 detail=f"HTTP {r.status_code}")

    @staticmethod
    def _too_large(what: str, limit: int) -> DownloadFailed:
        return DownloadFailed(f"{what} is too large to save (the limit is {limit // 1024 // 1024} MB).")

    def _read(self, r: httpx.Response, limit: int, what: str = "The page", head: bytes = b"", chunks=None) -> bytes:
        """The body, capped at `limit` bytes (checked against Content-Length first, then while reading)."""
        if int(r.headers.get("content-length") or 0) > limit:
            raise self._too_large(what, limit)
        body = bytearray(head)
        for chunk in (chunks if chunks is not None else r.iter_bytes()):
            body += chunk
            if len(body) > limit:
                raise self._too_large(what, limit)
        return bytes(body)

    @staticmethod
    def _as_response(r: httpx.Response, body: bytes) -> httpx.Response:
        headers = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length",
                                                                        "transfer-encoding")}
        resp = httpx.Response(r.status_code, headers=headers, content=body, request=r.request)
        resp.url_final = r.url  # type: ignore[attr-defined]
        return resp

    def _get(self, url: str, limit: int = MAX_PAGE_BYTES, headers: dict | None = None) -> httpx.Response:
        """GET a whole (small) body with the identity ladder and a size cap."""
        with self._open(url, headers) as r:
            return self._as_response(r, self._read(r, limit))

    def api(self, url: str, accept: str | None = None, headers: dict | None = None) -> httpx.Response | None:
        """A public API call as an honest client (any status); None when the API can't be reached at all."""
        h = {"User-Agent": HONEST_UA, **({"Accept": accept} if accept else {}), **(headers or {})}
        try:
            return self.http.get(url, headers=h, timeout=httpx.Timeout(20, connect=10))
        except httpx.HTTPError:
            return None

    # -- articles --------------------------------------------------------------------------------------------------
    def extract(self, url: str) -> tuple[str | None, str, str | None, datetime | None, str | None]:
        """(title, text, author, date, lead_image_url) for an article page."""
        r = self._get(url)
        return self._extract_html(r.text, str(getattr(r, "url_final", r.request.url)))

    @staticmethod
    def _extract_html(page: str, final_url: str) -> tuple[str | None, str, str | None, datetime | None, str | None]:
        import trafilatura

        doc = trafilatura.bare_extraction(page, url=final_url, include_comments=False, include_tables=True,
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

    def _article(self, url: str, page: str, final_url: str, dest_dir: Path) -> DownloadResult:
        title, text, author, date, image = self._extract_html(page, final_url)
        if len(text) < THIN_CHARS:
            title, text, author, date, image = self._thin_page(url, page, (title, text, author, date, image))
        images = [p for p in [save_image(self.http, image, dest_dir, "image_0")] if p] if image else []
        host = urlsplit(url).hostname
        return DownloadResult(video_path=None, kind="web", title=title, body_text=text[:MAX_ARTICLE_CHARS],
                              image_paths=images, uploader_handle=host.removeprefix("www.") if host else None,
                              uploader_name=author, posted_at=date, raw={"url": url, "title": title, "author": author})

    def _thin_page(self, url: str, page: str, first: tuple) -> tuple:
        """A page with (almost) no readable text: render its JavaScript if that's allowed and possible, else say why
        it can't be read."""
        reason = thin_page_reason(page)
        mode = self.opt("render_js", "off")
        if mode == "auto" and reason in ("js", None) and playwright_available():
            try:
                rendered, final = render_page(url, int(self.opt("render_timeout_s", 30)))
            except Exception as e:  # noqa: BLE001 — browser missing, crashed or timed out
                raise DownloadFailed("This page needs JavaScript, and rendering it in a browser failed. Tap Retry "
                                     "later, or share a screenshot or PDF of it instead.",
                                     detail=f"render_js: {type(e).__name__}: {e}"[:500]) from e
            out = self._extract_html(rendered, final)
            if len(out[1]) >= THIN_CHARS:
                return out
            reason = thin_page_reason(rendered) or reason
            if reason in ("js", None):
                reason = "empty"
        if reason == "login":
            raise DownloadFailed("This page needs a login, so Scrollback can't read it. Share a screenshot or a PDF "
                                 "of it instead.", detail="thin page: login")
        if reason == "paywall":
            raise DownloadFailed("This article is behind a paywall, so its text can't be read. Share a screenshot or "
                                 "a PDF of it instead.", detail="thin page: paywall")
        if reason == "js":
            if mode == "auto":
                raise DownloadFailed("This page builds its text with JavaScript, and JavaScript rendering is on but "
                                     f"Playwright isn't installed on the server ({RENDER_HELP}).",
                                     detail="render_js: auto; playwright not installed")
            raise DownloadFailed("This page builds its text with JavaScript, which Scrollback doesn't run by default. "
                                 "Turn on pipeline.steps.fetch.render_js: auto (Settings › Pipeline; needs Playwright), "
                                 "or share a screenshot or PDF of the page instead.", detail="thin page: needs JavaScript")
        raise DownloadFailed("Couldn't read this page's text (it may need JavaScript or a login). Share a screenshot "
                             "or PDF of it instead.", detail=f"thin page: {reason or 'unknown'}")

    # -- routing ---------------------------------------------------------------------------------------------------
    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        from app.pipeline.hosts import host_strategies

        for strategy in host_strategies():
            try:
                if not strategy.match(url, self):
                    continue
                result = strategy.fetch(url, self, Path(dest_dir))
            except DownloadFailed:
                raise
            except Exception:  # noqa: BLE001 — a broken strategy falls back to reading the page itself
                log.exception("host strategy %s failed for %s; reading the page instead", getattr(strategy, "name", strategy), url)
                continue
            if result is not None:
                return result
        return self.fetch_routed(url, Path(dest_dir))

    def fetch_routed(self, url: str, dest_dir: Path, *, title: str | None = None,
                     extra: dict | None = None) -> DownloadResult:
        """GET a link and hand its body to the right reader, by its real content type."""
        from app.pipeline import documents as docs

        with self._open(url) as r:
            ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
            final_url = str(r.url)
            name = filename_from(r, final_url)
            chunks = r.iter_bytes()
            head = bytearray()
            for chunk in chunks:
                head += chunk
                if len(head) >= 8192:
                    break
            head = bytes(head)
            what = docs.classify(head, ctype, name)
            if what == "html":
                resp = self._as_response(r, self._read(r, MAX_PAGE_BYTES, "The page", head, chunks))
                page, final = resp.text, final_url
            elif what == "image":
                body = self._read(r, MAX_IMAGE_BYTES, "The image", head, chunks)
            elif what in ("audio", "video"):
                limit = int(self.opt("max_audio_mb", 300)) * 1024 * 1024
                return self._media_file(r, what, head, chunks, limit, ctype, name, url, dest_dir, title)
            elif what == "document":
                limit = int(self.opt("max_document_mb", 50)) * 1024 * 1024
                body = self._read(r, limit, "This document", head, chunks)
            elif what == "old_office":
                raise DownloadFailed("Old Word/Excel/PowerPoint files (.doc, .xls, .ppt) can't be read. Save it as "
                                     ".docx/.xlsx/.pptx or PDF and upload that instead.", detail=f"OLE2 {ctype}")
            else:
                raise DownloadFailed(f"Can't read {('“' + ctype + '” files') if ctype else 'this kind of file'} — "
                                     "Scrollback saves web pages, documents (PDF, Word, PowerPoint, Excel, EPUB, text), "
                                     "images and audio.", detail=f"unsupported: {ctype} {name}")
        if what == "html":
            return self._article(url, page, final, dest_dir)
        if what == "image":
            ext = IMG_EXT.get(ctype) or {"image/png": ".png"}.get(ctype) or ".jpg"
            import filetype

            kind = filetype.guess(body[:8192])
            ext = IMG_EXT.get(kind.mime, ext) if kind else ext
            path = Path(dest_dir) / f"image_0{ext}"
            path.write_bytes(body)
            return DownloadResult(video_path=None, kind="web", body_text="", image_paths=[path], raw={"url": url})
        fmt = docs.document_format(body, ctype, name)
        if fmt is None:
            raise DownloadFailed(f"Can't read this file{(' (' + name + ')') if name else ''} — it isn't a document "
                                 "Scrollback understands.", detail=f"unknown document: {ctype}")
        host = urlsplit(url).hostname
        return document_result(body, fmt, dest_dir, filename=name, origin="link", url=url, title=title,
                               uploader_handle=host.removeprefix("www.") if host else None, extra=extra)

    def _media_file(self, r, what, head, chunks, limit, ctype, name, url, dest_dir, title) -> DownloadResult:
        """Stream an audio/video file to disk (podcasts can be big) for the media + transcription steps."""
        from app.pipeline import documents as docs

        if int(r.headers.get("content-length") or 0) > limit:
            raise self._too_large("This audio file" if what == "audio" else "This video", limit)
        if what == "audio":
            fmt, ext = docs.audio_format(ctype, name)
            dest = Path(dest_dir) / f"source_audio{ext}"
        else:
            fmt, ext = "mp4", ".mp4"
            dest = Path(dest_dir) / "original.mp4"
        size = 0
        with open(dest, "wb") as f:
            f.write(head)
            size = len(head)
            for chunk in chunks:
                size += len(chunk)
                if size > limit:
                    f.close()
                    dest.unlink(missing_ok=True)
                    raise self._too_large("This audio file" if what == "audio" else "This video", limit)
                f.write(chunk)
        host = urlsplit(url).hostname
        handle = host.removeprefix("www.") if host else None
        if what == "video":
            return DownloadResult(video_path=dest, kind="video", title=title or name, uploader_handle=handle,
                                  creator_platform="web", raw={"url": url})
        return audio_result(dest, fmt, filename=name, size=size, origin="link", title=title, uploader_handle=handle,
                            url=url)


def _write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def document_result(data: bytes, fmt: str, dest_dir: Path, *, filename: str | None, origin: str,
                    url: str | None = None, title: str | None = None, author: str | None = None,
                    published: datetime | None = None, uploader_handle: str | None = None,
                    stored: Path | None = None, extra: dict | None = None,
                    prefix: str | None = None) -> DownloadResult:
    """Read a document and describe it for the item: text (+ a lead image or scanned-page images), metadata, and the
    original file kept next to it (`stored` = it's already on disk, e.g. an upload)."""
    from app.pipeline import documents as docs

    doc = docs.convert(data, fmt, filename)
    dest_dir = Path(dest_dir)
    for old in [*dest_dir.glob("document.*"), *dest_dir.glob("page_*.jpg"), dest_dir / "cover.jpg"]:
        if stored is None or old != stored:
            old.unlink(missing_ok=True)
    path = stored or _write(dest_dir / f"document{doc.ext}", data)
    thumb = _write(dest_dir / "cover.jpg", doc.lead_image) if doc.lead_image else None
    pages = [_write(dest_dir / f"page_{i:02d}.jpg", img) for i, img in enumerate(doc.page_images)]
    info = docs.describe(doc, size=len(data), filename=filename, path=None, origin=origin) | (extra or {})
    body = doc.text if not prefix else f"{prefix.strip()}\n\n{doc.text}".strip()
    return DownloadResult(video_path=None, kind="document", title=title or doc.title, body_text=body,
                          image_paths=pages, uploader_handle=uploader_handle, creator_platform="web",
                          uploader_name=author or doc.author, posted_at=published or doc.published,
                          document=info, document_path=path, thumb_path=thumb,
                          raw={"url": url, "format": doc.format, "pages": doc.pages, "filename": filename})


def audio_result(path: Path, fmt: str, *, filename: str | None, size: int, origin: str, title: str | None = None,
                 uploader_handle: str | None = None, url: str | None = None) -> DownloadResult:
    """An audio file on disk (podcast episode, talk, voice memo) with whatever its tags say."""
    from app.pipeline.media import audio_tags

    tags = audio_tags(path)
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", filename or "").replace("_", " ").strip() or None
    return DownloadResult(video_path=path, kind="audio", title=title or tags.get("title") or stem,
                          uploader_handle=uploader_handle, creator_platform="web",
                          uploader_name=tags.get("artist") or tags.get("album_artist"),
                          posted_at=_tag_date(tags.get("date")), duration_s=tags.get("duration"),
                          caption=tags.get("comment") or tags.get("description"),
                          audio={"format": fmt, "label": fmt.upper(), "size_bytes": size, "filename": filename,
                                 "origin": origin, "album": tags.get("album")},
                          raw={"url": url, "format": fmt, "filename": filename})


def _tag_date(value) -> datetime | None:
    s = str(value or "").strip()
    try:
        if re.fullmatch(r"\d{4}", s):
            return datetime(int(s), 1, 1, tzinfo=timezone.utc)
        return datetime.fromisoformat(s[:10]).replace(tzinfo=timezone.utc) if s else None
    except ValueError:
        return None


class StoredFileFetcher:
    """`document` and `audio` items: an uploaded file is read again from disk; a saved link is fetched again."""

    def __init__(self, web: WebFetcher):
        self.web = web

    def configure(self, options) -> None:
        self.web.configure(options)

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        import json

        from app.pipeline import documents as docs

        dest_dir = Path(dest_dir)
        upload = next((p for p in sorted(dest_dir.glob("upload.*")) if p.suffix != ".json"), None)
        if upload is None:
            if url:
                return self.web.download(url, dest_dir, cookies)
            raise DownloadFailed("The uploaded file is missing — delete this item and upload it again.")
        try:
            meta = json.loads((dest_dir / "upload.json").read_text())
        except (OSError, ValueError):
            meta = {}
        name = meta.get("filename") or upload.name
        with open(upload, "rb") as f:
            head = f.read(8192)
        what = docs.classify(head, meta.get("mime"), name)
        if what == "audio" or (what == "video" and upload.suffix in docs.AUDIO_EXT):
            fmt, _ = docs.audio_format(meta.get("mime"), upload.name)
            return audio_result(upload, fmt, filename=name, size=upload.stat().st_size, origin="upload")
        data = upload.read_bytes()
        fmt = docs.document_format(data, meta.get("mime"), name)
        if fmt is None:
            raise DownloadFailed("This file isn't a document Scrollback can read.")
        return document_result(data, fmt, dest_dir, filename=name, origin="upload", stored=upload)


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


BSKY_API = "https://public.api.bsky.app/xrpc"
_BSKY_POST = re.compile(r"/profile/([^/?#]+)/post/([^/?#]+)")
_BSKY_THREAD_DEPTH = 25  # how far to follow the author's own replies ("1/n" threads)


def _iso(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def _bsky_text(record: dict) -> str:
    """The post's text with shortened links ("example.com/some-arti...") put back to the full URL from its facets."""
    text = record.get("text") or ""
    raw = text.encode("utf-8")
    links = []
    for facet in record.get("facets") or []:
        idx = facet.get("index") or {}
        uri = next((f.get("uri") for f in facet.get("features") or []
                    if f.get("$type") == "app.bsky.richtext.facet#link" and f.get("uri")), None)
        start, end = idx.get("byteStart"), idx.get("byteEnd")
        if uri and isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(raw):
            links.append((start, end, uri))
    for start, end, uri in sorted(links, reverse=True):
        raw = raw[:start] + uri.encode("utf-8") + raw[end:]
    return raw.decode("utf-8", errors="replace") if links else text


@dataclass
class _BskyEmbed:
    images: list[tuple[str, str]] = field(default_factory=list)  # (fullsize URL, alt text)
    video: dict | None = None
    external: dict | None = None
    quote: dict | None = None  # an app.bsky.embed.record#view*'s inner record


def _bsky_embed(view: dict | None) -> _BskyEmbed:
    """What a hydrated embed (#view) carries: images, a video, a link card and/or a quoted post."""
    out = _BskyEmbed()
    view = view or {}
    kind = view.get("$type", "")
    if kind.startswith("app.bsky.embed.recordWithMedia"):  # a quote plus its own images/video/link card
        out = _bsky_embed(view.get("media"))
        out.quote = (view.get("record") or {}).get("record")
    elif kind.startswith("app.bsky.embed.record"):
        out.quote = view.get("record")
    elif kind.startswith("app.bsky.embed.images"):
        out.images = [(i["fullsize"], i.get("alt") or "") for i in view.get("images") or [] if i.get("fullsize")]
    elif kind.startswith("app.bsky.embed.gallery"):  # the newer up-to-10-photo carousel
        out.images = [(i["fullsize"], i.get("alt") or "") for i in view.get("items") or [] if i.get("fullsize")]
    elif kind.startswith("app.bsky.embed.video"):
        out.video = view
    elif kind.startswith("app.bsky.embed.external"):
        out.external = view.get("external")
    return out


class BlueskyFetcher:
    """Bluesky via its public AppView — no account or key: the handle resolves to a DID, then the post's thread gives
    the post, its media, its quote and the author's own follow-up replies. A post's video is an HLS stream, which the
    video downloader (yt-dlp has a Bluesky extractor) turns into one MP4."""

    def __init__(self, http: httpx.Client | None = None, video: Downloader | None = None):
        self.http = http or default_http()
        self.video = video
        self.comments = 0  # pipeline.steps.fetch.comments

    def configure(self, options) -> None:
        self.comments = getattr(options, "comments", self.comments)

    def _get(self, method: str, params: dict) -> httpx.Response:
        try:
            r = self.http.get(f"{BSKY_API}/{method}", params=params, headers={"User-Agent": API_UA})
        except httpx.HTTPError as e:
            raise unreachable(e, "Bluesky") from e
        if r.status_code in TEMPORARY_STATUS:
            raise TemporaryFailure("Bluesky is busy right now.", detail=f"{method}: HTTP {r.status_code}")
        return r

    def _did(self, ident: str) -> str:
        if ident.startswith("did:"):
            return ident
        r = self._get("com.atproto.identity.resolveHandle", {"handle": ident})
        did = r.json().get("did") if r.status_code == 200 else None
        if not did:
            raise DownloadFailed(f"Couldn't find the Bluesky account @{ident} — it may have changed its handle or "
                                 "been deleted.", detail=f"resolveHandle: HTTP {r.status_code} {r.text[:200]}")
        return did

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        m = _BSKY_POST.search(urlsplit(url).path)
        if not m:
            raise DownloadFailed("Couldn't work out which Bluesky post this is.")
        did, rkey = self._did(m.group(1)), m.group(2)
        r = self._get("app.bsky.feed.getPostThread", {"uri": f"at://{did}/app.bsky.feed.post/{rkey}",
                                                       "depth": _BSKY_THREAD_DEPTH, "parentHeight": 0})
        thread = r.json().get("thread") if r.status_code == 200 else None
        kind = (thread or {}).get("$type", "")
        if kind.endswith("#blockedPost"):
            raise DownloadFailed("This Bluesky post can't be viewed — its author has blocked or limited who sees it.")
        if not thread or not thread.get("post"):
            raise DownloadFailed("Couldn't load this post — it may be deleted or private.",
                                 detail=f"getPostThread: HTTP {r.status_code} {r.text[:200]}")
        post = thread["post"]
        author = post.get("author") or {}
        posts = [post, *self._continuation(thread, author.get("did"))]
        sections, image_urls, video, quote = [], [], None, None
        for p in posts:
            parts = _bsky_embed(p.get("embed"))
            block = _bsky_text(p.get("record") or {}).strip()
            notes = [f"[Image: {alt}]" for _, alt in parts.images if alt]
            if parts.video and parts.video.get("alt"):
                notes.append(f"[Video: {parts.video['alt']}]")
            if (ext := parts.external) and (ext.get("title") or ext.get("description")):
                notes.append("Link: " + " — ".join(v for v in (ext.get("title"), ext.get("description")) if v)
                             + (f" ({ext['uri']})" if ext.get("uri") else ""))
            sections.append("\n".join(s for s in (block, *notes) if s))
            image_urls += [u for u, _ in parts.images]
            video = video or (parts.video if p is post else None)
            quote = quote or parts.quote
        text = "\n\n".join(s for s in sections if s)
        if quote:
            text += self._quote(quote, image_urls)
        images = []
        for src in image_urls[:MAX_IMAGES]:
            if (saved := save_image(self.http, src, dest_dir, f"image_{len(images)}")):
                images.append(saved)
        video_path = self._video(f"https://bsky.app/profile/{did}/post/{rkey}", dest_dir) if video else None
        if video and not images and video.get("thumbnail"):
            if (thumb := save_image(self.http, video["thumbnail"], dest_dir, "image_0")):
                images.append(thumb)
        replies = [r["post"] for r in thread.get("replies") or [] if (r.get("post") or {}).get("record")]
        mine = {p.get("uri") for p in posts}
        comments = clean(({"text": _bsky_text(p["record"]), "likes": p.get("likeCount"),
                           "creator": (p.get("author") or {}).get("did") == author.get("did")}
                          for p in replies if p.get("uri") not in mine), self.comments) if self.comments else None
        handle = author.get("handle")
        record = post.get("record") or {}
        return DownloadResult(
            video_path=video_path, body_text=text.strip(), image_paths=images,
            uploader_handle=handle if handle and handle != "handle.invalid" else author.get("did"),
            uploader_name=author.get("displayName") or None,
            posted_at=_iso(record.get("createdAt")) or _iso(post.get("indexedAt")),
            like_count=post.get("likeCount"), comment_count=post.get("replyCount"),
            raw={"uri": post.get("uri"), "cid": post.get("cid"), "did": author.get("did"), "handle": handle,
                 "likes": post.get("likeCount"), "reposts": post.get("repostCount"), "replies": post.get("replyCount"),
                 "quotes": post.get("quoteCount"), "created_at": record.get("createdAt"),
                 "thread_posts": len(posts), "lang": (record.get("langs") or [None])[0]},
            comments=comments,
        )

    @staticmethod
    def _continuation(thread: dict, did: str | None) -> list[dict]:
        """The author's own replies chained under the post (a "1/n" thread), oldest first at each step."""
        out, node = [], thread
        while did and len(out) < _BSKY_THREAD_DEPTH:
            mine = [r for r in node.get("replies") or [] if r.get("$type", "").endswith("#threadViewPost")
                    and ((r.get("post") or {}).get("author") or {}).get("did") == did]
            if not mine:
                break
            node = min(mine, key=lambda r: ((r["post"].get("record") or {}).get("createdAt") or ""))
            out.append(node["post"])
        return out

    @staticmethod
    def _quote(rec: dict, image_urls: list[str]) -> str:
        kind = rec.get("$type", "")
        if kind.endswith("#viewNotFound") or kind.endswith("#viewDetached"):
            return "\n\n(Quoting a post that is no longer available.)"
        if kind.endswith("#viewBlocked"):
            return "\n\n(Quoting a post that can't be viewed.)"
        if not kind.endswith("#viewRecord"):
            return ""  # a quoted feed, list or starter pack: nothing worth reading
        handle = (rec.get("author") or {}).get("handle", "?")
        text = f"\n\nQuoting @{handle}: {_bsky_text(rec.get('value') or {})}"
        for e in rec.get("embeds") or []:
            parts = _bsky_embed(e)
            image_urls += [u for u, _ in parts.images]
            text += "".join(f"\n[Image: {alt}]" for _, alt in parts.images if alt)
            if (ext := parts.external) and ext.get("title"):
                text += f"\nLink: {ext['title']}" + (f" ({ext['uri']})" if ext.get("uri") else "")
        return text

    def _video(self, url: str, dest_dir: Path) -> Path | None:
        if self.video is None:
            return None
        try:
            return self.video.download(url, dest_dir, None).video_path
        except DownloadFailed as e:  # keep the text and thumbnail; the video is a bonus
            log.info("bluesky video download failed for %s: %s", url, e.detail or e)
            return None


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

    def configure(self, options) -> None:
        if callable(getattr(self.video, "configure", None)):
            self.video.configure(options)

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


_TT_POST = re.compile(r"^https?://(?:www\.|m\.)?tiktok\.com/@([\w.-]*)/(video|photo)/(\d+)")
_TT_SHORT = re.compile(r"^https?://(?:(?:vm|vt)\.tiktok\.com/|(?:www\.)?tiktok\.com/t/)")
_TT_REGION_PAGE = re.compile(r"^(?:https?://[^/]+)?/[a-z]{2}/about/?(?:[?#]|$)")


class TikTokFetcher:
    """TikTok via yt-dlp, no account needed: the video plus its caption, author, counts and posted time. A photo post
    (a slideshow set to music) has no video, so it keeps the caption, counts and cover image instead."""

    def __init__(self, video: Downloader, http: httpx.Client | None = None):
        self.video, self.http = video, http or default_http()

    def _resolve_short(self, url: str) -> str:
        """vm.tiktok.com/<code> and tiktok.com/t/<code> redirect to /@user/video/<id>; follow just the redirects."""
        try:
            r = self.http.head(url, headers={"User-Agent": CRAWLER_UA}, follow_redirects=True)
            for hop in [*r.history, r]:
                target = urljoin(str(hop.url), str(hop.headers.get("location") or hop.url))
                if (m := _TT_POST.match(target)):
                    return f"https://www.tiktok.com/@{m.group(1)}/{m.group(2)}/{m.group(3)}"
        except httpx.HTTPError:
            pass
        return url  # yt-dlp's own short-link extractor gets a second try

    def _region_blocked(self, url: str) -> bool:
        """TikTok answers from countries where it is banned with a redirect to its "/<country>/about" page."""
        try:
            r = self.http.head(url, headers={"User-Agent": CRAWLER_UA}, follow_redirects=False)
        except httpx.HTTPError:
            return False
        return r.is_redirect and bool(_TT_REGION_PAGE.match(r.headers.get("location") or ""))

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        if _TT_SHORT.match(url):
            url = self._resolve_short(url)
        m = _TT_POST.match(url)
        try:
            if m and m.group(2) == "photo":
                return self._photo(url, dest_dir)
            try:
                result = self.video.download(url, dest_dir, None)
            except NoVideo:  # a photo post behind a /video/ link
                return self._photo(url, dest_dir)
        except TemporaryFailure:
            raise
        except DownloadFailed as e:
            if self._region_blocked(url):
                raise DownloadFailed("TikTok isn't available in the country this server is in, so it can't be saved "
                                     "from here.", detail=e.detail or str(e)) from e
            raise
        return self._finish(result, url)

    def _photo(self, url: str, dest_dir: Path) -> DownloadResult:
        info_of = getattr(self.video, "info", None)
        if info_of is None:
            raise DownloadFailed("This TikTok is a photo post, which can't be saved yet.")
        # yt-dlp reads a photo post through its /video/ address (the post's music is its only format)
        info = info_of(_TT_POST.sub(lambda m: f"https://www.tiktok.com/@{m.group(1)}/video/{m.group(3)}", url))
        result = result_from_info(info, None)
        if (thumb := info.get("thumbnail")) and (saved := save_image(self.http, thumb, dest_dir, "image_0")):
            result.image_paths = [saved]
        if not (result.caption or "").strip() and not result.image_paths:
            raise DownloadFailed("Couldn't read this TikTok photo post — it has no caption and its photos "
                                 "couldn't be downloaded.", detail=f"yt-dlp info keys: {sorted(info)[:40]}")
        result.duration_s = None  # that's the music's length
        result.raw["photo_post"] = True
        return self._finish(result, url)

    @staticmethod
    def _finish(result: DownloadResult, url: str) -> DownloadResult:
        """Note the post's canonical link (used to re-key a short link to the post's id)."""
        raw = dict(result.raw or {})
        if (vid := str(raw.get("id") or "")).isdigit():
            m = _TT_POST.match(url)
            handle = (m.group(1) if m and m.group(3) == vid else "") or raw.get("uploader") or ""
            what = "photo" if raw.get("photo_post") else "video"
            raw["resolved_url"] = f"https://www.tiktok.com/@{handle}/{what}/{vid}"
        result.raw = raw
        return result
