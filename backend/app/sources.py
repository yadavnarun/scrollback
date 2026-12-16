"""Turn whatever the share sheet sent into a supported source: kind + dedupe key + canonical URL."""
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.instagram import UnsupportedUrl, parse_instagram_url

NO_LINK = "Share a link or an image — that didn't contain one."
_URL = re.compile(r"https?://[^\s<>\"']+", re.I)
_BARE_IG = re.compile(r"(?:www\.|m\.)?(?:instagram\.com|instagr\.am)/\S+", re.I)
_YT_ID = r"([A-Za-z0-9_-]{11})"
_TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|dclid|msclkid|igsh|igshid|mc_cid|mc_eid|ref_src)$", re.I)


@dataclass(frozen=True)
class ParsedSource:
    kind: str
    key: str
    url: str


def _youtube(host: str, path: str, query: dict) -> str | None:
    if host.endswith("youtu.be"):
        m = re.match(rf"^/{_YT_ID}", path)
    elif "youtube.com" in host:
        m = re.match(rf"^/(?:shorts|live|embed|v)/{_YT_ID}", path)
        if not m and path.startswith("/watch") and re.fullmatch(_YT_ID, query.get("v", "")):
            return query["v"]
    else:
        return None
    return m.group(1) if m else None


_ARXIV = re.compile(r"^/(?:abs|pdf|html)/((?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?)(?:\.pdf)?/?$")
_BSKY = re.compile(r"^/profile/((?:did:[a-z]+:[A-Za-z0-9._:%-]+)|[A-Za-z0-9.-]+)/post/([A-Za-z0-9._~:-]+)/?$")
_TIKTOK_HOSTS = ("tiktok.com", "www.tiktok.com", "m.tiktok.com")
_TIKTOK_SHORT_HOSTS = ("vm.tiktok.com", "vt.tiktok.com")
_TIKTOK_POST = re.compile(r"^/@([\w.-]*)/(video|photo)/(\d+)")
_TIKTOK_BARE = re.compile(r"^/(?:v/|embed/(?:v2/)?|share/video/)(\d+)")  # old mobile, embed and share links
_GOOGLE_FILE = re.compile(r"^/(document|presentation|spreadsheets)/d/([A-Za-z0-9_-]{20,})")


def _same_document(host: str, parts) -> tuple[str, str] | None:
    """One key for the different links to the same paper/file: an arXiv paper's abstract, PDF and HTML pages; a Google
    Doc's /edit, /view and /preview links."""
    if host.removeprefix("www.") == "arxiv.org" and (m := _ARXIV.match(parts.path)):
        return f"web:arxiv.org/abs/{m.group(1)}", f"https://arxiv.org/abs/{m.group(1)}"
    if host == "docs.google.com" and (m := _GOOGLE_FILE.match(parts.path)):
        gid = dict(parse_qsl(parts.query)).get("gid") or (re.search(r"gid=(\d+)", parts.fragment or "") or [None, None])[1]
        url = f"https://docs.google.com/{m.group(1)}/d/{m.group(2)}/edit" + (f"?gid={gid}" if gid else "")
        return f"web:docs.google.com/{m.group(1)}/d/{m.group(2)}" + (f"?gid={gid}" if gid else ""), url
    return None


def _normalize_web(parts) -> tuple[str, str]:
    """Drop tracking params, fragment and trailing slash; key ignores scheme and www."""
    host = (parts.hostname or "").lower()
    if (same := _same_document(host, parts)) is not None:
        return same
    path = parts.path.rstrip("/")
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k)])
    netloc = host + (f":{parts.port}" if parts.port else "")
    url = urlunsplit((parts.scheme.lower(), netloc, path or "/", query, ""))
    key_host = host.removeprefix("www.")
    return f"web:{key_host}{path}" + (f"?{query}" if query else ""), url


def _tiktok(host: str, path: str) -> ParsedSource | None:
    if host in _TIKTOK_HOSTS and (m := _TIKTOK_POST.match(path)):
        user, what, vid = m.groups()
        return ParsedSource("tiktok", f"tiktok:{vid}", f"https://www.tiktok.com/@{user}/{what}/{vid}")
    if host in _TIKTOK_HOSTS and (m := _TIKTOK_BARE.match(path)):
        return ParsedSource("tiktok", f"tiktok:{m.group(1)}", f"https://www.tiktok.com/@/video/{m.group(1)}")
    # Short links (vm.tiktok.com/<code>, tiktok.com/t/<code>) only redirect to the post: parse_source stays offline, so
    # they're keyed by the code and re-keyed to the post's id once the fetch has followed the redirect.
    m = (re.match(r"^/([A-Za-z0-9]+)/?$", path) if host in _TIKTOK_SHORT_HOSTS
         else re.match(r"^/t/([A-Za-z0-9]+)/?$", path) if host in _TIKTOK_HOSTS else None)
    if m:
        code = m.group(1)
        url = f"https://{host}/{code}/" if host in _TIKTOK_SHORT_HOSTS else f"https://www.tiktok.com/t/{code}/"
        return ParsedSource("tiktok", f"tiktok-share:{code}", url)
    return None


def parse_source(text: str) -> ParsedSource:
    text = text or ""
    m = _URL.search(text)
    if not m and _BARE_IG.search(text):
        m = _BARE_IG.search(text)
    if not m:
        raise UnsupportedUrl(NO_LINK)
    raw = m.group(0).rstrip(".,);!?")
    if not raw.lower().startswith("http"):
        raw = "https://" + raw
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower()
    path = parts.path
    query = dict(parse_qsl(parts.query))

    if "instagram.com" in host or "instagr.am" in host:
        if (mm := re.match(r"^/share/(?:(?:reels?|p|tv)/)?([A-Za-z0-9_-]+)", path)):
            # newer app share links carry a share id, not the reel's code; resolved during fetch
            return ParsedSource("instagram", f"ig-share:{mm.group(1)}", f"https://www.instagram.com{mm.group(0)}/")
        p = parse_instagram_url(raw)
        if p.kind == "profile":
            return ParsedSource("creator", f"creator:instagram:{p.handle.lower()}", p.url)
        return ParsedSource("instagram", f"ig:{p.shortcode}", p.url)

    if "youtube.com" in host and (mm := re.match(r"^/(@[\w.-]+|channel/[\w-]+|c/[\w.-]+|user/[\w.-]+)", path)):
        ident = mm.group(1)
        handle = ident.lstrip("@").split("/")[-1].lower()
        url = f"https://www.youtube.com/{ident}"
        return ParsedSource("creator", f"creator:youtube:{handle}", url)

    if (yt := _youtube(host, path, query)):
        return ParsedSource("youtube", f"yt:{yt}", f"https://www.youtube.com/watch?v={yt}")

    if host.split(".")[-2:] in (["x", "com"], ["twitter", "com"], ["fxtwitter", "com"], ["vxtwitter", "com"]):
        if (mm := re.match(r"^/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d+)", path)):
            return ParsedSource("x", f"x:{mm.group(2)}", f"https://x.com/{mm.group(1)}/status/{mm.group(2)}")

    if host == "redd.it" and (mm := re.match(r"^/([a-z0-9]+)", path)):
        return ParsedSource("reddit", f"reddit:{mm.group(1)}", f"https://www.reddit.com/comments/{mm.group(1)}/")
    if host.endswith("reddit.com"):
        if (mm := re.match(r"^/r/([^/]+)/comments/([a-z0-9]+)", path)):
            return ParsedSource("reddit", f"reddit:{mm.group(2)}",
                                f"https://www.reddit.com/r/{mm.group(1)}/comments/{mm.group(2)}/")
        if (mm := re.match(r"^/comments/([a-z0-9]+)", path)):
            return ParsedSource("reddit", f"reddit:{mm.group(1)}", f"https://www.reddit.com/comments/{mm.group(1)}/")
        if (mm := re.match(r"^/r/([^/]+)/s/([A-Za-z0-9]+)", path)):
            return ParsedSource("reddit", f"reddit-share:{mm.group(2)}",
                                f"https://www.reddit.com/r/{mm.group(1)}/s/{mm.group(2)}")

    if host.removeprefix("www.") in ("bsky.app", "main.bsky.dev") and (mm := _BSKY.match(path)):
        # Keyed by the author as written in the link (handle or DID) + the post's record key. A DID never changes and a
        # handle can, but turning a handle into its DID takes a network call, and parse_source stays offline (it runs
        # on every share and on whole imports). Links shared from the app use the handle, so the same post dedupes.
        ident, rkey = mm.group(1).lower(), mm.group(2)
        return ParsedSource("bluesky", f"bluesky:{ident}/{rkey}", f"https://bsky.app/profile/{ident}/post/{rkey}")

    if (tiktok := _tiktok(host, path)) is not None:
        return tiktok

    if host == "news.ycombinator.com" and path == "/item" and query.get("id", "").isdigit():
        return ParsedSource("hn", f"hn:{query['id']}", f"https://news.ycombinator.com/item?id={query['id']}")

    if parts.scheme.lower() in ("http", "https") and host:
        from app.pipeline.source_registry import match_plugin

        if (plugged := match_plugin(raw)) is not None:  # installed source plugins, before the generic web fallback
            return plugged
        key, url = _normalize_web(parts)
        return ParsedSource("web", key, url)
    raise UnsupportedUrl(NO_LINK)
