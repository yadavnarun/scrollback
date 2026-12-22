from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Creator, MetricsSnapshot, Reel
from app.storage import Storage

BLOCKED_HINTS = ("login", "rate-limit", "rate limit", "cookies", "401", "403", "checkpoint", "not available")


class DownloadFailed(Exception):
    """A download that didn't work. The message is shown to the owner, so it must be plain and actionable; put
    library/OS error text in `detail` (kept in reels.error_detail and the logs)."""

    def __init__(self, message: str, detail: str | None = None):
        super().__init__(message)
        self.detail = detail


class DownloadBlocked(DownloadFailed):
    pass


class TemporaryFailure(DownloadFailed):
    """Rate limit or a server hiccup — worth retrying automatically later."""


class NoVideo(DownloadFailed):
    """The link worked but the post has no video (e.g. a TikTok photo post, whose only "format" is its music)."""


@dataclass
class DownloadResult:
    video_path: Path | None
    caption: str | None = None
    title: str | None = None
    body_text: str | None = None
    image_paths: list[Path] = field(default_factory=list)
    captions: list[dict] | None = None  # creator-made subtitles as [{start, end, text}]
    captions_lang: str | None = None
    captions_kind: str = "manual"  # "manual" (the creator's) or "auto" (YouTube's automatic captions, long videos)
    uploader_handle: str | None = None
    uploader_name: str | None = None
    posted_at: datetime | None = None
    duration_s: float | None = None
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    raw: dict = field(default_factory=dict)
    # Set by the generic link reader (app.pipeline.fetchers.WebFetcher) once it knows what a link really is: a saved
    # "web" link can turn out to be a "document" (PDF, DOCX, …), an "audio" file or a "video" file.
    kind: str | None = None
    document: dict | None = None        # features.document: format, label, pages, author, … (documents.describe)
    document_path: Path | None = None   # the original document file, kept for "Open original"
    audio: dict | None = None           # features.audio: format, label, size_bytes, filename, origin
    thumb_path: Path | None = None      # a ready-made thumbnail (first page of a PDF, an e-book cover)
    creator_platform: str | None = None  # platform to file uploader_handle under (default: the item's kind)
    creator_url: str | None = None
    comments: list[dict] | None = None  # top comments: [{text, likes, creator?}] (app.pipeline.comments); None = not read


class Downloader(Protocol):
    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult: ...


GONE_HINTS = ("unavailable", "removed", "deleted", "private", "404", "does not exist", "no longer")


def classify_ytdlp_error(message: str) -> DownloadFailed:
    low = message.lower()
    if any(h in low for h in BLOCKED_HINTS):
        return DownloadBlocked("The site refused the download.", detail=message)
    if any(h in low for h in GONE_HINTS):
        return DownloadFailed("This post isn't available any more — it may have been deleted or made private.",
                              detail=message)
    return DownloadFailed("Couldn't download this video. Tap Retry later, or delete it.", detail=message)


def unreachable(e: Exception, what: str = "That website") -> DownloadFailed:
    """A connection error (DNS, refused, TLS) in plain words; the OS error text goes to `detail`."""
    from app.net import PRIVATE_URL_MESSAGE, PrivateAddress

    if isinstance(e, PrivateAddress):
        return DownloadFailed(PRIVATE_URL_MESSAGE, detail=str(e.request.url))
    low = str(e).lower()
    if any(h in low for h in ("nodename nor servname", "name or service not known", "getaddrinfo",
                              "temporary failure in name resolution", "no address associated")):
        return DownloadFailed(f"{what} couldn't be found — check the link.", detail=str(e))
    return DownloadFailed(f"Couldn't connect to {what[0].lower() + what[1:] if what.startswith('That') else what}. "
                          "Check the link, or tap Retry later.", detail=str(e))


_RAW_KEYS = ("id", "title", "description", "uploader", "uploader_id", "channel", "timestamp", "duration",
             "view_count", "like_count", "comment_count", "repost_count", "width", "height", "webpage_url", "tags",
             "thumbnail")


def pick_handle(info: dict) -> str | None:
    """The creator's @handle. Instagram's uploader_id is a numeric account id; its username is in `channel`. TikTok's
    username is `uploader` (`channel` is the display name, `uploader_id` a numeric id)."""
    key = (info.get("extractor_key") or "").lower()
    order = (("channel", "uploader_id", "uploader") if key.startswith("instagram") else ("uploader",)
             if key.startswith("tiktok") else ("uploader_id", "channel", "uploader"))
    for field in order:
        value = str(info.get(field) or "").lstrip("@").strip()
        if value and not value.isdigit() and " " not in value:
            return value
    return None


def pick_name(info: dict) -> str | None:
    """The creator's display name: `uploader`, except on TikTok where that's the @handle and the name is `channel`."""
    if (info.get("extractor_key") or "").lower().startswith("tiktok"):
        return info.get("channel") or info.get("creator") or None
    return info.get("uploader")


def result_from_info(info: dict, video_path: Path | None) -> DownloadResult:
    """A yt-dlp info dict as a DownloadResult (without subtitles)."""
    ts = info.get("timestamp")
    return DownloadResult(
        video_path=video_path,
        caption=info.get("description"),
        title=info.get("title") if (info.get("extractor_key") or "").lower().startswith("youtube") else None,
        uploader_handle=pick_handle(info),
        uploader_name=pick_name(info),
        posted_at=datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None,
        duration_s=info.get("duration"),
        view_count=info.get("view_count"),
        like_count=info.get("like_count"),
        comment_count=info.get("comment_count"),
        raw={k: info.get(k) for k in _RAW_KEYS if info.get(k) is not None},
    )


class YtDlpDownloader:
    def __init__(self, max_height: int | None = None, auto_captions_over_s: int = 900, comments: int = 0):
        self.max_height = max_height
        self.comments = comments  # pipeline.steps.fetch.comments
        self.auto_captions_over_s = auto_captions_over_s  # pipeline.steps.fetch.youtube_auto_captions_over_s

    def configure(self, options) -> None:
        self.auto_captions_over_s = getattr(options, "youtube_auto_captions_over_s", self.auto_captions_over_s)
        self.comments = getattr(options, "comments", self.comments)

    def captions(self, info: dict) -> tuple[list[dict] | None, str | None, str]:
        """A YouTube video's subtitles: the creator's, else (videos longer than auto_captions_over_s) YouTube's
        automatic ones; (None, None, …) = transcribe it ourselves."""
        over = self.auto_captions_over_s
        return _fetch_captions(info, allow_auto=bool(over) and (info.get("duration") or 0) > over)

    def info(self, url: str) -> dict:
        """The post's metadata without downloading anything (for posts with no video, like TikTok photo posts)."""
        import yt_dlp

        opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "retries": 2, "skip_download": True}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False) or {}
        except yt_dlp.utils.DownloadError as e:
            raise classify_ytdlp_error(str(e)) from e

    def download(self, url: str, dest_dir: Path, cookies: Path | None) -> DownloadResult:
        import yt_dlp

        h = self.max_height
        fmt = (f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/b[height<={h}][ext=mp4]/bv*[height<={h}]+ba/b[height<={h}]/best"
               if h else "best[ext=mp4]/best")
        opts = {
            "outtmpl": str(Path(dest_dir) / "original.%(ext)s"),
            "format": fmt,
            "merge_output_format": "mp4",
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "retries": 2,
        }
        if cookies and cookies.exists():
            opts["cookiefile"] = str(cookies)
        if self.comments:
            n = str(self.comments)
            opts |= {"getcomments": True,  # YouTube and Instagram; one more request. No reply threads.
                     "extractor_args": {"youtube": {"comment_sort": ["top"], "max_comments": [n, n, "0", "0"]}}}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                try:
                    info = ydl.extract_info(url, download=True)
                except yt_dlp.utils.DownloadError as e:
                    # Comments are a bonus: when they are what broke, save the post without them.
                    if not self.comments or type(classify_ytdlp_error(str(e))) is not DownloadFailed:
                        raise
                    ydl.params["getcomments"] = False
                    info = ydl.extract_info(url, download=True)
                if info.get("_type") == "playlist":
                    entries = [e for e in info.get("entries") or [] if e]
                    info = next((e for e in entries if e.get("vcodec") not in (None, "none")), entries[0] if entries else {})
                path = Path(ydl.prepare_filename(info)) if info else None
        except yt_dlp.utils.DownloadError as e:
            raise classify_ytdlp_error(str(e)) from e
        if not info or info.get("vcodec") == "none" or not path or not path.exists():
            if path and info and info.get("vcodec") == "none":
                path.unlink(missing_ok=True)  # an audio-only "video" (a TikTok photo post's music): not kept
            raise NoVideo("This post has no video")
        result = result_from_info(info, path)
        if self.comments and info.get("comments") is not None:
            from app.pipeline.comments import from_ytdlp

            result.comments = from_ytdlp(info, self.comments)
        if (info.get("extractor_key") or "").lower().startswith("youtube"):
            result.captions, result.captions_lang, result.captions_kind = self.captions(info)
        return result


PROFILE_URLS = {
    "instagram": "https://www.instagram.com/{h}/", "youtube": "https://www.youtube.com/@{h}",
    "x": "https://x.com/{h}", "reddit": "https://www.reddit.com/user/{h}", "hn": "https://news.ycombinator.com/user?id={h}",
    "bluesky": "https://bsky.app/profile/{h}", "tiktok": "https://www.tiktok.com/@{h}",
}


def upsert_creator(session: Session, platform: str, handle: str | None, name: str | None,
                   profile_url: str | None = None) -> Creator | None:
    if not handle:
        return None
    handle = handle.lstrip("@").lower()[:100]
    creator = session.scalar(select(Creator).where(Creator.platform == platform, Creator.handle == handle))
    if creator is None:
        url = profile_url or (PROFILE_URLS[platform].format(h=handle) if platform in PROFILE_URLS else None)
        creator = Creator(platform=platform, handle=handle, display_name=name, profile_url=url)
        session.add(creator)
        session.flush()
    return creator


def _fetch_captions(info: dict, allow_auto: bool = False) -> tuple[list[dict] | None, str | None, str]:
    """(segments, language, "manual" | "auto"); (None, None, …) = transcribe it ourselves."""
    from app.pipeline.captions import parse_vtt, pick_caption_track

    track = pick_caption_track(info, allow_auto=allow_auto)
    if not track:
        return None, None, "manual"
    try:
        import httpx

        r = httpx.get(track[1], timeout=20, follow_redirects=True)
        segs = parse_vtt(r.text, auto=track[2] == "auto") if r.status_code == 200 else []
    except Exception:  # noqa: BLE001 — fall back to speech recognition
        return None, None, track[2]
    return (segs or None), track[0].split("-")[0], track[2]


def _rekey_reddit_share(session: Session, reel: Reel, raw: dict) -> None:
    """A Reddit share link (/s/...) becomes the post's real key, so later shares of the post dedupe."""
    if reel.kind != "reddit" or not reel.source_key.startswith("reddit-share:") or not raw.get("id"):
        return
    key = f"reddit:{raw['id']}"
    if session.scalar(select(Reel.id).where(Reel.source_key == key)):
        return  # already saved under its real key; keep this one as is
    reel.source_key = key
    sub = raw.get("subreddit")
    reel.url = (f"https://www.reddit.com/r/{sub}/comments/{raw['id']}/" if sub
                else f"https://www.reddit.com/comments/{raw['id']}/")


def _rekey_instagram_share(session: Session, reel: Reel, raw: dict) -> None:
    import re

    if reel.kind != "instagram" or not reel.source_key.startswith("ig-share:"):
        return
    m = re.search(r"/reel/([A-Za-z0-9_-]+)/", raw.get("resolved_url") or "")
    if not m:
        return
    key = f"ig:{m.group(1)}"
    if session.scalar(select(Reel.id).where(Reel.source_key == key)):
        return
    reel.source_key, reel.url = key, f"https://www.instagram.com/reel/{m.group(1)}/"


def _rekey_tiktok_share(session: Session, reel: Reel, raw: dict) -> None:
    """A TikTok short link (vm.tiktok.com/<code>, tiktok.com/t/<code>) becomes the post's real key once resolved."""
    if reel.kind != "tiktok" or not reel.source_key.startswith("tiktok-share:"):
        return
    if not str(raw.get("id") or "").isdigit():
        return
    key = f"tiktok:{raw['id']}"
    if session.scalar(select(Reel.id).where(Reel.source_key == key)):
        return
    reel.source_key = key
    reel.url = raw.get("resolved_url") or f"https://www.tiktok.com/@{raw.get('uploader') or ''}/video/{raw['id']}"


# Kinds a link can move between once its real content type is known (a "web" link that serves a PDF becomes a
# "document"). Plugin kinds and the other built-ins never change kind.
CONVERTIBLE_KINDS = ("web", "document", "audio", "video")


def _apply_kind(reel: Reel, result: DownloadResult) -> None:
    new = result.kind
    if not new or new == reel.kind or reel.kind not in CONVERTIBLE_KINDS or new not in CONVERTIBLE_KINDS:
        return
    from app.config import get_settings

    if not get_settings().source_enabled(new):
        names = {"document": "documents", "audio": "audio files", "video": "video files", "web": "web pages"}
        raise DownloadFailed(f"This link is {('a ' + new) if new != 'audio' else 'an audio file'}, and saving "
                             f"{names[new]} is turned off (sources.{new}.enabled in Settings › Pipeline).")
    reel.kind = new


def fetch_step(session: Session, reel: Reel, storage: Storage, downloader: Downloader) -> None:
    d = storage.reel_dir(reel.id)
    cookies = storage.cookies_path if storage.cookies_path.exists() and reel.kind == "instagram" else None
    result = downloader.download(reel.url, d, cookies)
    _apply_kind(reel, result)
    if result.uploader_handle and reel.creator_id is None:  # keep the creator a followed-channel poll assigned
        creator = upsert_creator(session, result.creator_platform or reel.kind, result.uploader_handle,
                                 result.uploader_name, result.creator_url)
        reel.creator_id = creator.id if creator else None
    reel.caption = result.caption
    reel.posted_at = result.posted_at
    reel.duration_s = result.duration_s
    if result.raw:
        reel.raw_meta = result.raw
    _rekey_reddit_share(session, reel, result.raw or {})
    _rekey_instagram_share(session, reel, result.raw or {})
    _rekey_tiktok_share(session, reel, result.raw or {})
    if (result.raw or {}).get("preview_only"):
        reel.features = {**(reel.features or {}), "partial": True}
    elif (reel.features or {}).get("partial"):
        reel.features = {k: v for k, v in reel.features.items() if k != "partial"}
    if result.title:
        reel.source_title = result.title
    if result.body_text is not None:
        reel.body_text = result.body_text
    if result.video_path:
        reel.video_path = storage.relative(result.video_path)
    if result.captions:
        text = " ".join(s["text"] for s in result.captions)
        reel.transcript_original, reel.transcript_lang = text, result.captions_lang
        reel.transcript_en = text if result.captions_lang == "en" else ""
        reel.transcript_segments = result.captions
        reel.features = {**(reel.features or {}), "captions": result.captions_kind or "manual"}
    elif (reel.features or {}).get("captions"):
        reel.features = {k: v for k, v in reel.features.items() if k != "captions"}  # subtitles gone — transcribe
    if result.image_paths:
        reel.images = [storage.relative(p) for p in result.image_paths]
    elif result.kind is not None and reel.images:
        reel.images = []  # re-read link: its old images (e.g. scanned pages) are gone
    feats = dict(reel.features or {})
    if result.document is not None:
        doc = dict(result.document)
        doc["path"] = storage.relative(result.document_path) if result.document_path else None
        feats["document"] = doc
    elif result.kind is not None:
        feats.pop("document", None)
    if result.audio is not None:
        feats["audio"] = dict(result.audio)
    elif result.kind is not None:
        feats.pop("audio", None)
    if result.comments is not None:
        if result.comments:
            feats["comments"] = result.comments
        else:
            feats.pop("comments", None)
    reel.features = feats
    if result.thumb_path:
        reel.thumb_path = storage.relative(result.thumb_path)
    if any(v is not None for v in (result.view_count, result.like_count, result.comment_count)):
        session.add(MetricsSnapshot(reel_id=reel.id, views=result.view_count, likes=result.like_count,
                                    comments=result.comment_count, raw=result.raw))
    session.flush()
