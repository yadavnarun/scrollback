"""Where saved links come from: the built-in fetchers plus third-party source plugins.

A source plugin teaches Scrollback a new kind of link. It is any object with

    kind: str                                    # short id stored on each item (max 20 chars), e.g. "mastodon"
    def match(self, url: str) -> ParsedSource | None
        # claim a URL the built-ins don't recognise: return ParsedSource(kind, dedupe_key, canonical_url), else None
    def fetcher(self, ctx: SourceContext) -> Downloader
        # an object with download(url, dest_dir, cookies) -> DownloadResult (text, images and/or a video)

registered under the `scrollback.sources` entry-point group (the entry point may name the object, its class, or a
zero-argument factory). Built-in kinds always win, and plugins are only asked about URLs that would otherwise be
saved as a generic web page. See docs/extending.md.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import entry_points
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import httpx

from app.pipeline.fetch import Downloader

if TYPE_CHECKING:
    from app.config import Settings
    from app.sources import ParsedSource

log = logging.getLogger("scrollback.sources")
ENTRY_POINT_GROUP = "scrollback.sources"


@dataclass
class SourceContext:
    """What a fetcher factory gets: a shared HTTP client, the app settings, and the article fetcher (for link-outs)."""
    http: httpx.Client
    settings: "Settings"
    web: Downloader


@runtime_checkable
class SourcePlugin(Protocol):
    kind: str

    def match(self, url: str) -> "ParsedSource | None": ...

    def fetcher(self, ctx: SourceContext) -> Downloader: ...


def _builtin_factories() -> dict[str, Callable[[SourceContext], Downloader]]:
    from app.pipeline.fetch import YtDlpDownloader
    from app.pipeline.fetchers import (BlueskyFetcher, HnFetcher, ImageNoop, InstagramFetcher, RedditFetcher,
                                       StoredFileFetcher, TikTokFetcher, XFetcher)

    return {
        "instagram": lambda c: InstagramFetcher(YtDlpDownloader(), c.http),
        "youtube": lambda c: YtDlpDownloader(max_height=720),
        "x": lambda c: XFetcher(c.http),
        "reddit": lambda c: RedditFetcher(c.http, c.settings.reddit_client_id, c.settings.reddit_client_secret, None, c.web),
        "hn": lambda c: HnFetcher(c.http, c.web),
        "bluesky": lambda c: BlueskyFetcher(c.http, YtDlpDownloader(max_height=720)),
        "tiktok": lambda c: TikTokFetcher(YtDlpDownloader(max_height=720), c.http),
        "web": lambda c: c.web,
        "document": lambda c: StoredFileFetcher(c.web),  # PDFs, Office files, e-books… (uploaded, or a link that is one)
        "audio": lambda c: StoredFileFetcher(c.web),     # podcasts and other audio files
        "image": lambda c: ImageNoop(),
        "video": lambda c: ImageNoop(),  # uploaded screen recordings are already on disk
        "note": lambda c: ImageNoop(),   # saved Ask answers carry their own text
    }


BUILTIN_KINDS = ("instagram", "youtube", "tiktok", "x", "reddit", "hn", "bluesky", "web", "document", "audio", "image",
                 "video", "note", "creator")


@lru_cache
def plugin_sources() -> tuple[SourcePlugin, ...]:
    """Installed source plugins, loaded once. A plugin that fails to load is logged and skipped."""
    out: list[SourcePlugin] = []
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            obj = ep.load()
            if isinstance(obj, type) or (callable(obj) and not isinstance(obj, SourcePlugin)):
                obj = obj()
        except Exception:  # noqa: BLE001
            log.exception("source plugin %r (%s) failed to load", ep.name, ep.value)
            continue
        if not isinstance(obj, SourcePlugin):
            log.warning("source plugin %r doesn't provide kind/match/fetcher; skipped", ep.name)
            continue
        if obj.kind in BUILTIN_KINDS or len(obj.kind) > 20:
            log.warning("source plugin %r: kind %r clashes with a built-in or is over 20 chars; skipped", ep.name, obj.kind)
            continue
        out.append(obj)
    return tuple(out)


def match_plugin(url: str) -> "ParsedSource | None":
    for plugin in plugin_sources():
        try:
            parsed = plugin.match(url)
        except Exception:  # noqa: BLE001 — a buggy plugin must not break saving links
            log.exception("source plugin %r failed to match %s", plugin.kind, url)
            continue
        if parsed is not None:
            return parsed
    return None


def build_fetchers(settings: "Settings", http: httpx.Client | None = None) -> dict[str, Downloader]:
    """kind -> fetcher for every built-in source and every installed plugin."""
    from app.pipeline.fetchers import WebFetcher, default_http

    http = http or default_http()
    ctx = SourceContext(http=http, settings=settings, web=WebFetcher(http))
    fetchers = {kind: make(ctx) for kind, make in _builtin_factories().items()}
    for plugin in plugin_sources():
        try:
            fetchers[plugin.kind] = plugin.fetcher(ctx)
        except Exception:  # noqa: BLE001
            log.exception("source plugin %r failed to build its fetcher", plugin.kind)
    return fetchers
