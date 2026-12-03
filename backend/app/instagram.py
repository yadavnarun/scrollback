import re
from dataclasses import dataclass
from typing import Literal

_URL_RE = re.compile(r"(?:https?://)?(?:www\.|m\.)?(?:instagram\.com|instagr\.am)/[^\s]*", re.I)
_REEL_RE = re.compile(r"^(?:[\w.]+/)?(?:reels?|p|tv)/([A-Za-z0-9_-]+)")
_HANDLE_RE = re.compile(r"^([A-Za-z0-9._]{1,30})/?$")
_RESERVED = {"explore", "accounts", "stories", "direct", "about", "legal", "developer", "reels", "p", "tv"}


class UnsupportedUrl(ValueError):
    pass


@dataclass(frozen=True)
class ParsedUrl:
    kind: Literal["reel", "profile"]
    url: str
    shortcode: str | None = None
    handle: str | None = None


def parse_instagram_url(text: str) -> ParsedUrl:
    match = _URL_RE.search(text or "")
    if not match:
        raise UnsupportedUrl("That doesn't look like an Instagram link.")
    path = re.sub(r"^(?:https?://)?[^/]+/", "", match.group(0)).split("?")[0].split("#")[0]
    if m := _REEL_RE.match(path):
        code = m.group(1)
        return ParsedUrl(kind="reel", shortcode=code, url=f"https://www.instagram.com/reel/{code}/")
    if (m := _HANDLE_RE.match(path)) and m.group(1).lower() not in _RESERVED:
        handle = m.group(1)
        return ParsedUrl(kind="profile", handle=handle, url=f"https://www.instagram.com/{handle}/")
    raise UnsupportedUrl("Only reels can be saved right now.")
