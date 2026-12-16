"""Find every link in something a user exported from another app (docs/importing.md).

Everything here is pure parsing of untrusted bytes: no network, no database. Supported inputs:

- pasted text with links in it (any text: one per line, a chat log, a note…)
- browser bookmarks (the Netscape bookmark HTML Chrome, Edge, Firefox and Safari export), Pocket's HTML export, and
  Instagram's saved_posts.html: every <a href>
- CSV: Pocket (2025 export), Raindrop, Readwise Reader, Google Takeout YouTube playlists ("Video ID" column), or any
  CSV with a url/link column
- JSON: Instagram "Download your information" saved_posts.json / saved_collections.json (string_map_data → href, or
  the newer label_values form), or any JSON holding links
- a .zip of the above (an Instagram or Takeout export, Pocket's pocket.zip): only the files that matter are read

Safety: the caller caps the upload size; zip members are read with a hard cap on their real (not declared)
decompressed size and a cap on the total; HTML goes through the standard library's HTMLParser (no DTDs, no entity
expansion, no XML parser at all); JSON nesting and size are bounded; only http(s) links are kept.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from html.parser import HTMLParser

MAX_LINKS = 20_000             # links read from one input before we stop looking
MAX_MEMBER_BYTES = 25 * 1024 * 1024    # one file inside a zip, decompressed
MAX_ZIP_TOTAL = 60 * 1024 * 1024       # every file read from one zip, decompressed
MAX_ZIP_MEMBERS = 20_000               # entries listed in a zip's directory
MAX_JSON_NODES = 2_000_000

_URL = re.compile(r"https?://[^\s<>\"'`\]\[{}|\\^]+", re.I)
_TRAILING = ".,);!?:'\"»>"
URL_HEADERS = ("url", "link", "href", "address", "source url", "original url", "original_url", "source_url", "video url",
               "permalink", "web url", "page url")
VIDEO_ID_HEADERS = ("video id", "video_id", "videoid")
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


class ImportFormatError(ValueError):
    """The input can't be read; the message is shown to the user."""


@dataclass
class Found:
    """Links found in an input, in order of appearance (duplicates kept: the caller dedupes by source key)."""
    links: list[str] = field(default_factory=list)
    source: str = "text"       # what it looked like: text, bookmarks, pocket, raindrop, readwise, csv, instagram, takeout
    truncated: bool = False    # stopped at MAX_LINKS

    def add(self, url: str | None) -> None:
        if not url or self.truncated:
            return
        url = clean_url(url)
        if url is None:
            return
        if len(self.links) >= MAX_LINKS:
            self.truncated = True
            return
        self.links.append(url)


def clean_url(raw: str) -> str | None:
    """An http(s) URL, trimmed of whitespace and trailing punctuation, else None (javascript:, place:, chrome://…)."""
    url = (raw or "").strip().rstrip(_TRAILING)
    if not re.match(r"^https?://[^\s/]+", url, re.I) or len(url) > 4000:
        return None
    return url


# ---------- text ----------

def links_in_text(text: str, found: Found | None = None) -> Found:
    found = found or Found()
    for m in _URL.finditer(text or ""):
        found.add(m.group(0))
        if found.truncated:
            break
    return found


# ---------- HTML (bookmarks, Pocket, Instagram's HTML export) ----------

class _Anchors(HTMLParser):
    def __init__(self, found: Found):
        super().__init__(convert_charrefs=True)
        self.found = found

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.found.add(href)

    def unknown_decl(self, data):  # a CDATA / marked section: nothing we need
        pass


def links_in_html(text: str, found: Found | None = None) -> Found:
    found = found or Found()
    p = _Anchors(found)
    try:
        p.feed(text)
        p.close()
    except Exception:  # noqa: BLE001 — HTMLParser is lenient; anything it still chokes on, fall back to the raw text
        return links_in_text(text, found)
    return found


def _html_source(text: str) -> str:
    head = text[:4000].lower()
    if "netscape-bookmark" in head or "<dt><a" in head.replace(" ", "")[:4000]:
        return "bookmarks"
    if "pocket" in head:
        return "pocket"
    if "instagram" in text[:20000].lower():
        return "instagram"
    return "html"


# ---------- CSV ----------

def links_in_csv(text: str, found: Found | None = None) -> Found:
    """The url/link column of a CSV (or YouTube video ids, as Google Takeout writes them). A CSV without either is
    read as text. Older Takeout playlist files start with a few lines about the playlist before the real header, so
    the header is looked for in the first rows."""
    found = found or Found()
    try:
        rows = csv.reader(io.StringIO(text))
        header: list[str] | None = None
        col, video_col = None, None
        for n, row in enumerate(rows):
            if header is None:
                low = [c.strip().lower().lstrip("﻿") for c in row]
                col = next((low.index(h) for h in URL_HEADERS if h in low), None)
                video_col = next((low.index(h) for h in VIDEO_ID_HEADERS if h in low), None)
                if col is not None or video_col is not None:
                    header = low
                elif n >= 10:
                    break
                continue
            if col is not None and col < len(row) and row[col].strip():
                found.add(row[col])
            elif video_col is not None and video_col < len(row) and _YT_ID.match(row[video_col].strip()):
                found.add(f"https://www.youtube.com/watch?v={row[video_col].strip()}")
            if found.truncated:
                break
    except csv.Error as e:
        raise ImportFormatError(f"That CSV file couldn't be read ({e}).") from None
    if header is None:
        return links_in_text(text, found)
    if found.source == "text":
        found.source = _csv_source(header)
    return found


def _csv_source(header: list[str]) -> str:
    h = set(header)
    if "video id" in h:
        return "takeout"
    if {"time_added", "status"} <= h or {"time_added", "tags"} <= h:
        return "pocket"
    if {"folder", "cover", "excerpt"} & h and "url" in h:
        return "raindrop"
    if "document tags" in h or "reading progress" in h or "saved date" in h:
        return "readwise"
    return "csv"


def _looks_like_csv(text: str, filename: str) -> bool:
    if filename.endswith((".csv", ".tsv")):
        return True
    first = text.lstrip("﻿").split("\n", 1)[0].lower()
    return "," in first and any(h in [c.strip().strip('"') for c in first.split(",")] for h in URL_HEADERS + VIDEO_ID_HEADERS)


# ---------- JSON (Instagram export, anything else holding links) ----------

def links_in_json(text: str, found: Found | None = None) -> Found:
    """Every http(s) string in the document, in document order. Instagram's saved_posts.json keeps each saved post
    as {"title": <owner>, "string_map_data": {"Saved on": {"href": <post url>, "timestamp": …}}} under
    "saved_saved_media" (saved_collections.json: "saved_saved_collections"; newer exports: "label_values" lists of
    {"label", "value", "href"}). Walking every string covers all of those; profile links among them are dropped later
    (they'd mean "follow", not "save")."""
    found = found or Found()
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as e:
        raise ImportFormatError(f"That JSON file couldn't be read ({str(e)[:120]}).") from None
    if isinstance(data, dict) and any(k.startswith("saved_saved") for k in data):
        found.source = "instagram"
    stack, nodes = [data], 0
    while stack:
        node = stack.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES or found.truncated:
            break
        if isinstance(node, str):
            if node.startswith(("http://", "https://")):
                found.add(node)
        elif isinstance(node, dict):
            stack.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            stack.extend(reversed(node))
    if found.source == "text":
        ig = sum("instagram.com/" in u for u in found.links)
        found.source = "instagram" if found.links and ig * 2 >= len(found.links) else "json"
    return found


# ---------- zip (Instagram / Takeout / Pocket exports) ----------

_IG_SAVED = re.compile(r"(^|/)saved_(posts|collections)\.(json|html?)$", re.I)
_TAKEOUT_PLAYLIST = re.compile(r"(^|/)youtube[^/]*/(playlists|playlist)/[^/]+\.csv$", re.I)
_POCKET_PART = re.compile(r"(^|/)part_\d+\.csv$", re.I)
_BOOKMARKS = re.compile(r"(^|/)[^/]*bookmarks[^/]*\.html?$", re.I)
READABLE = (".json", ".html", ".htm", ".csv", ".txt")


def _read_member(z: zipfile.ZipFile, info: zipfile.ZipInfo, budget: int) -> bytes:
    """A member's bytes, refusing more than MAX_MEMBER_BYTES or the remaining budget: the declared size isn't trusted,
    the stream is cut off at the cap."""
    cap = min(MAX_MEMBER_BYTES, budget)
    if info.file_size > cap:
        raise ImportFormatError(f"{info.filename} in that zip is too big to import ({info.file_size // (1024 * 1024)} MB).")
    try:
        with z.open(info) as f:
            data = f.read(cap + 1)
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError):
        raise ImportFormatError(f"{info.filename} in that zip is damaged or can't be read.") from None
    if len(data) > cap:
        raise ImportFormatError("That zip expands to more than Scrollback reads in one import.")
    return data


def links_in_zip(data: bytes) -> Found:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportFormatError("That zip file is damaged or isn't really a zip.") from None
    with z:
        infos = []
        for n, info in enumerate(z.infolist()):
            if n >= MAX_ZIP_MEMBERS:
                break
            if not info.is_dir() and not (info.flag_bits & 0x1):  # skip encrypted members
                infos.append(info)
        picks = [i for i in infos if _IG_SAVED.search(i.filename)]
        source = "instagram"
        if not picks:
            picks, source = [i for i in infos if _TAKEOUT_PLAYLIST.search(i.filename)], "takeout"
        if not picks:
            picks, source = [i for i in infos if _POCKET_PART.search(i.filename)], "pocket"
        if not picks:
            picks, source = [i for i in infos if _BOOKMARKS.search(i.filename)], "bookmarks"
        if not picks:
            readable = [i for i in infos if i.filename.lower().endswith(READABLE)]
            if len(readable) == 1:  # a zip around one export file
                picks, source = readable, ""
        if not picks:
            raise ImportFormatError("Couldn't find saved links in that zip. For Instagram, upload "
                                    "your_instagram_activity/saved/saved_posts.json from the export (see docs/importing.md).")
        found, budget = Found(), MAX_ZIP_TOTAL
        for info in picks[:200]:
            raw = _read_member(z, info, budget)
            budget -= len(raw)
            sub = parse_bytes(raw, info.filename, allow_zip=False)
            for link in sub.links:
                found.add(link)
            if not source:
                source = sub.source
            if found.truncated:
                break
        found.source = source or "text"
        return found


# ---------- entry point ----------

def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")  # never fails: URLs are ASCII anyway


def parse_bytes(data: bytes, filename: str | None = None, allow_zip: bool = True) -> Found:
    """Links in an uploaded file, whatever it is."""
    name = (filename or "").lower()
    if data[:4] == b"PK\x03\x04" or name.endswith(".zip"):
        if not allow_zip:
            raise ImportFormatError("A zip inside a zip isn't read — unzip it and upload the file inside.")
        return links_in_zip(data)
    return parse_text(decode(data), name)


def parse_text(text: str, filename: str = "") -> Found:
    stripped = text.lstrip("﻿ \t\r\n")
    if filename.endswith(".json") or stripped.startswith(("{", "[")):
        try:
            return links_in_json(stripped)
        except ImportFormatError:
            if filename.endswith(".json"):
                raise
    head = stripped[:2000].lower()
    if filename.endswith((".html", ".htm")) or head.startswith(("<!doctype", "<html", "<dl", "<meta")) or "<a href" in head:
        found = links_in_html(stripped)
        found.source = _html_source(stripped)
        return found
    if _looks_like_csv(stripped, filename):
        return links_in_csv(stripped)
    return links_in_text(stripped)


# ---------- YouTube playlists ----------

_PLAYLIST = re.compile(r"^https?://(?:www\.|m\.|music\.)?youtube\.com/playlist\?(?:[^#\s]*&)?list=([A-Za-z0-9_-]+)", re.I)


def playlist_id(url: str) -> str | None:
    """The list id of a YouTube playlist page link (watch links that merely carry &list= are left as one video)."""
    m = _PLAYLIST.match((url or "").strip())
    return m.group(1) if m else None
