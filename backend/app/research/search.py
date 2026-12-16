"""Web search and paper lookups for Deeper.

Engines: `ddgs` (default; no key, rotates across public engines), `searxng` (your own instance), or any installed
plugin in the `scrollback.searchers` entry-point group whose name is set as `research.engine` in the config.
A searcher is anything with `search(query: str, n: int) -> list[Hit]`.

Papers are also looked up in OpenAlex (open scholarly index; optional OPENALEX_API_KEY)."""
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.metadata import entry_points
from typing import Protocol

import httpx

from app.config import SEARCHER_ENTRY_POINTS, get_settings

log = logging.getLogger("reel.research")
ENTRY_POINT_GROUP = SEARCHER_ENTRY_POINTS
HONEST_UA = "Scrollback/0.1 (+https://github.com/yadavnarun/scrollback; researching a saved item for its owner)"


@dataclass
class Hit:
    title: str
    url: str
    snippet: str = ""
    meta: dict = field(default_factory=dict)


class Searcher(Protocol):
    def search(self, query: str, n: int) -> list[Hit]: ...


class DdgsSearcher:
    name = "ddgs"

    def search(self, query: str, n: int) -> list[Hit]:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException

        try:
            rows = DDGS(timeout=15).text(query, max_results=n, backend="auto")
        except DDGSException:
            return []
        # some engines hand back their own redirect paths ("/go/v1/…") instead of the page: useless as a source
        return [Hit(r.get("title") or r["href"], r["href"], r.get("body") or "") for r in rows
                if (r.get("href") or "").startswith(("http://", "https://"))]


class SearxngSearcher:
    name = "searxng"

    def __init__(self, base_url: str, http: httpx.Client | None = None):
        self.base_url, self.http = base_url.rstrip("/"), http or httpx.Client(timeout=20)

    def search(self, query: str, n: int) -> list[Hit]:
        r = self.http.get(f"{self.base_url}/search", params={"q": query, "format": "json"},
                          headers={"User-Agent": HONEST_UA})
        r.raise_for_status()
        return [Hit(x.get("title") or x["url"], x["url"], x.get("content") or "")
                for x in (r.json().get("results") or [])[:n] if x.get("url")]


@lru_cache
def plugin_searchers() -> dict:
    out = {}
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            obj = ep.load()
            out[ep.name] = obj() if isinstance(obj, type) else obj
        except Exception:  # noqa: BLE001
            log.exception("searcher plugin %r failed to load", ep.name)
    return out


def configured_searcher() -> Searcher:
    """The searcher named by `research.engine`: a plugin of that name wins over a built-in. A name nothing provides
    (e.g. a plugin uninstalled, or one that failed to load) raises ValueError saying so."""
    cfg = get_settings().research
    if cfg.engine in plugin_searchers():
        return plugin_searchers()[cfg.engine]
    if cfg.engine == "searxng":
        if not cfg.searxng_url:
            raise ValueError("research.engine is searxng but research.searxng_url isn't set")
        return SearxngSearcher(cfg.searxng_url)
    if cfg.engine == "ddgs":
        return DdgsSearcher()
    if cfg.engine in {ep.name for ep in entry_points(group=ENTRY_POINT_GROUP)}:
        raise ValueError(f"research.engine {cfg.engine!r}: the searcher plugin failed to load (the log has the error)")
    known = ", ".join(["ddgs", "searxng", *sorted(plugin_searchers())])
    raise ValueError(f"research.engine {cfg.engine!r} isn't a known searcher (known: {known}); install the plugin "
                     f"that provides it in the {ENTRY_POINT_GROUP!r} entry-point group, or pick one of those")


def wikipedia_search(query: str, n: int = 1, lang: str = "en", http: httpx.Client | None = None) -> list[Hit]:
    """Wikipedia's own search: always available, no key — the fallback when web search comes back empty."""
    http = http or httpx.Client(timeout=15)
    try:
        r = http.get(f"https://{lang}.wikipedia.org/w/api.php", headers={"User-Agent": HONEST_UA},
                     params={"action": "query", "list": "search", "srsearch": query, "srlimit": n, "format": "json"})
        rows = (r.json().get("query") or {}).get("search") or [] if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return []
    return [Hit(x["title"], f"https://{lang}.wikipedia.org/wiki/{x['title'].replace(' ', '_')}",
                re.sub(r"<[^>]+>", "", x.get("snippet") or "")) for x in rows if x.get("title")]


def openalex_search(query: str, n: int = 2, http: httpx.Client | None = None) -> list[dict]:
    """Research works about a query (for checking claims): [{title, url, year, cited_by, abstract}] with abstracts."""
    http = http or httpx.Client(timeout=20)
    key = get_settings().openalex_api_key
    try:
        r = http.get("https://api.openalex.org/works", headers={"User-Agent": HONEST_UA},
                     params={"search": query, "per_page": n * 3, "filter": "has_abstract:true", **({"api_key": key} if key else {})})
        rows = r.json().get("results") or [] if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return []
    out = []
    for w in rows:
        if w.get("title") and (abstract := _abstract(w.get("abstract_inverted_index"))):
            out.append({"title": w["title"], "url": w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") or w.get("id"),
                        "year": w.get("publication_year"), "cited_by": w.get("cited_by_count"), "abstract": abstract})
        if len(out) >= n:
            break
    return out


# ---------- OpenAlex (papers) ----------

def _abstract(inv: dict | None) -> str:
    """OpenAlex ships abstracts as an inverted index {word: [positions]}."""
    if not inv:
        return ""
    words: dict[int, str] = {}
    for w, pos in inv.items():
        for p in pos:
            words[p] = w
    return " ".join(words[i] for i in sorted(words))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def openalex_lookup(title_or_query: str, doi: str | None = None, http: httpx.Client | None = None) -> dict | None:
    """The best-matching work as {title, doi, url, year, authors, venue, cited_by, abstract, openalex_id, arxiv}, or
    None. A DOI is exact; a title search only counts when the title really matches (no "closest paper" guesses)."""
    http = http or httpx.Client(timeout=20)
    key = get_settings().openalex_api_key
    params = {"api_key": key} if key else {}
    try:
        if doi:
            r = http.get(f"https://api.openalex.org/works/doi:{doi}", params=params, headers={"User-Agent": HONEST_UA})
            work = r.json() if r.status_code == 200 else None
        else:
            r = http.get("https://api.openalex.org/works", params={"search": title_or_query, "per_page": 3, **params},
                         headers={"User-Agent": HONEST_UA})
            results = r.json().get("results") or [] if r.status_code == 200 else []
            want = _norm(title_or_query)
            work = next((w for w in results if want and (want in _norm(w.get("title") or "")
                                                         or _norm(w.get("title") or "") in want)), None)
    except (httpx.HTTPError, ValueError):
        return None
    if not work or not work.get("title"):
        return None
    ids = work.get("ids") or {}
    loc = work.get("primary_location") or {}
    arxiv = next((m.group(1) for u in [loc.get("landing_page_url") or "", *(ids.values() if ids else [])]
                  if isinstance(u, str) and (m := re.search(r"arxiv\.org/abs/([\w.\-/]+?)(?:v\d+)?$", u))), None)
    d = (work.get("doi") or "").replace("https://doi.org/", "") or None
    return {
        "title": work["title"], "doi": d, "year": work.get("publication_year"),
        "url": work.get("doi") or loc.get("landing_page_url") or work.get("id"),
        "authors": [a["author"]["display_name"] for a in (work.get("authorships") or [])[:8] if a.get("author")],
        "venue": ((loc.get("source") or {}).get("display_name")), "cited_by": work.get("cited_by_count"),
        "abstract": _abstract(work.get("abstract_inverted_index")), "openalex_id": (work.get("id") or "").rsplit("/", 1)[-1],
        "arxiv": arxiv,
    }
