"""Source plugins (`scrollback.sources` entry points) extend which links Scrollback can save."""
from types import SimpleNamespace

import pytest

from app.pipeline import source_registry
from app.pipeline.fetch import DownloadResult
from app.sources import ParsedSource, parse_source


class MastodonSource:
    kind = "mastodon"

    def match(self, url):
        if "mastodon.social/@" in url:
            return ParsedSource("mastodon", "mastodon:" + url.rsplit("/", 1)[-1], url)
        return None

    def fetcher(self, ctx):
        return SimpleNamespace(download=lambda url, dest, cookies: DownloadResult(video_path=None, body_text="toot"))


class Broken:
    kind = "broken"

    def match(self, url):
        raise RuntimeError("bug")

    def fetcher(self, ctx):
        raise RuntimeError("bug")


@pytest.fixture
def plugins(monkeypatch):
    eps = [SimpleNamespace(name="mastodon", value="pkg:MastodonSource", load=lambda: MastodonSource),
           SimpleNamespace(name="broken", value="pkg:Broken", load=lambda: Broken()),
           SimpleNamespace(name="clash", value="pkg:X", load=lambda: type("X", (MastodonSource,), {"kind": "web"})),
           SimpleNamespace(name="fails", value="pkg:Y", load=lambda: (_ for _ in ()).throw(ImportError("nope")))]
    monkeypatch.setattr(source_registry, "entry_points", lambda group: eps if group == "scrollback.sources" else [])
    source_registry.plugin_sources.cache_clear()
    yield
    source_registry.plugin_sources.cache_clear()


def test_plugins_claim_urls_before_generic_web(plugins):
    assert [p.kind for p in source_registry.plugin_sources()] == ["mastodon", "broken"]  # clash + failing load skipped
    p = parse_source("look https://mastodon.social/@someone/1234")
    assert p == ParsedSource("mastodon", "mastodon:1234", "https://mastodon.social/@someone/1234")
    assert parse_source("https://example.com/x").kind == "web"
    assert parse_source("https://www.youtube.com/watch?v=dQw4w9WgXcQ").kind == "youtube"  # built-ins win


def test_build_fetchers_adds_plugin_fetchers(plugins):
    from app.config import get_settings

    fetchers = source_registry.build_fetchers(get_settings())
    assert {"instagram", "youtube", "x", "reddit", "hn", "web", "image", "video", "note"} <= set(fetchers)
    assert fetchers["mastodon"].download("u", None, None).body_text == "toot"
    assert "broken" not in fetchers
