"""Hosts with clean public APIs, read through those APIs instead of scraping their pages.

`WebFetcher.download` asks each strategy in turn; the first whose `match` is true gets the link. A strategy is any
object with

    name: str
    def match(self, url: str, web: WebFetcher) -> bool
    def fetch(self, url: str, web: WebFetcher, dest_dir: Path) -> DownloadResult | None
        # None = "not something I handle after all" (e.g. an API rate limit): the page is read the normal way.
        # Raise DownloadFailed (plain words) for "this can't be saved" (a private repo, a non-public Google Doc).

Built-ins: GitHub, GitLab, Gitea/Forgejo (Codeberg…), arXiv, Wikipedia, public Google Docs/Slides/Sheets. More can be
installed as plugins under the `scrollback.hosts` entry-point group (see docs/extending.md); they're asked first.
`web` gives a strategy the shared HTTP client (`web.http`), `web.api(url)` (an honest-UA GET that returns None when
the API is unreachable), `web.fetch_routed(url, dest_dir, title=…)` (read any file/page by its content type) and
`web.opt(name, default)` (pipeline.steps.fetch options).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from functools import lru_cache
from importlib.metadata import entry_points
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, quote, unquote, urlsplit

from app.pipeline.fetch import DownloadFailed, DownloadResult

if TYPE_CHECKING:
    from app.pipeline.fetchers import WebFetcher

log = logging.getLogger("scrollback.hosts")
ENTRY_POINT_GROUP = "scrollback.hosts"
MAX_COMMENTS = 15
_MD_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")


def _iso(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def clean_markdown(md: str) -> str:
    """README markdown as readable text: badges, images, HTML tags and comments removed; headings/lists kept."""
    md = re.sub(r"<!--.*?-->", "", md or "", flags=re.S)
    md = re.sub(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)", "", md)            # linked badges
    md = _MD_IMAGE.sub(lambda m: m.group(1) if len(m.group(1)) > 3 else "", md)
    md = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", md, flags=re.S | re.I)
    md = re.sub(r"<img[^>]*>", "", md, flags=re.I)
    md = re.sub(r"</?[a-zA-Z][a-zA-Z0-9-]*(\s[^<>]*)?/?>", "", md)       # remaining HTML tags (keep their text)
    md = re.sub(r"[ \t]+\n", "\n", md)
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def _num(n) -> str:
    return f"{n:,}" if isinstance(n, int) else str(n)


def _facts(pairs: list[tuple[str, object]]) -> str:
    return " · ".join(f"{k}: {_num(v)}" for k, v in pairs if v not in (None, "", [], 0) or (k == "Stars" and v == 0))


def _comments(items: list[tuple[str, str]]) -> str:
    items = [(who, body.strip()) for who, body in items if body and body.strip()][:MAX_COMMENTS]
    return ("\n\nComments:\n" + "\n\n".join(f"- {who}: {body[:2000]}" for who, body in items)) if items else ""


def _result(url: str, *, title: str, body: str, handle: str | None, profile: str | None, name: str | None = None,
            posted: datetime | None = None, image: str | None = None, web: "WebFetcher", dest_dir: Path,
            raw: dict | None = None) -> DownloadResult:
    from app.pipeline.fetchers import save_image

    images = [p for p in [save_image(web.http, image, dest_dir, "image_0")] if p] if image else []
    return DownloadResult(video_path=None, kind="web", title=title, body_text=body.strip(), image_paths=images,
                          uploader_handle=handle, uploader_name=name, creator_platform="web", creator_url=profile,
                          posted_at=posted, raw={"url": url, **(raw or {})})


def _json(web: "WebFetcher", url: str, **kw):
    """(status, json-or-None) of an API call; (None, None) when unreachable."""
    r = web.api(url, **kw)
    if r is None:
        return None, None
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, None


def _text(web: "WebFetcher", url: str, **kw) -> str | None:
    r = web.api(url, **kw)
    return r.text if r is not None and r.status_code == 200 else None


# ---------------------------------------------------------------------------------------------------------------
# Code forges
# ---------------------------------------------------------------------------------------------------------------

_GH_RESERVED = {"settings", "orgs", "marketplace", "topics", "features", "about", "login", "join", "sponsors", "explore",
                "collections", "trending", "notifications", "pulls", "issues", "new", "apps", "enterprise", "pricing",
                "search", "users", "site", "security", "customer-stories", "readme", "codespaces", "organizations",
                "watching", "stars", "dashboard", "account", "contact", "events", "team", "solutions", "resources"}


class GitHub:
    """github.com: a repository (description, topics, stars, README), a file, an issue/PR or a release, through the
    REST API (60 requests/hour without a token; set GITHUB_TOKEN for more)."""
    name = "github"

    def _parts(self, url: str) -> list[str] | None:
        u = urlsplit(url)
        if (u.hostname or "").lower() not in ("github.com", "www.github.com"):
            return None
        parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
        if len(parts) < 2 or parts[0].lower() in _GH_RESERVED:
            return None
        parts[1] = parts[1].removesuffix(".git")
        return parts

    def match(self, url: str, web) -> bool:
        p = self._parts(url)
        return p is not None and (len(p) == 2 or p[2] in ("tree", "blob", "issues", "pull", "releases"))

    def _headers(self) -> dict:
        from app.config import get_settings

        token = get_settings().github_token
        return {"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"} if token else \
            {"X-GitHub-Api-Version": "2022-11-28"}

    def fetch(self, url, web, dest_dir):
        p = self._parts(url)
        owner, repo, rest = p[0], p[1], p[2:]
        api = f"https://api.github.com/repos/{owner}/{repo}"
        if rest[:1] == ["blob"] and len(rest) >= 3:
            raw = f"https://raw.githubusercontent.com/{owner}/{repo}/{'/'.join(quote(x) for x in rest[1:])}"
            return _file_result(web, raw, dest_dir, title=f"{'/'.join(rest[2:])} · {owner}/{repo}", url=url,
                                handle=f"github.com/{owner}", profile=f"https://github.com/{owner}")
        if rest[:1] in (["issues"], ["pull"]) and len(rest) >= 2 and rest[1].isdigit():
            status, d = _json(web, f"{api}/issues/{rest[1]}", accept="application/vnd.github+json", headers=self._headers())
            if status == 404:
                raise DownloadFailed("That GitHub issue doesn't exist, or the repository is private.", detail="HTTP 404")
            if status != 200 or not isinstance(d, dict):
                return None
            _, comments = _json(web, f"{api}/issues/{rest[1]}/comments?per_page={MAX_COMMENTS}",
                                accept="application/vnd.github+json", headers=self._headers())
            what = "Pull request" if "pull_request" in d or rest[0] == "pull" else "Issue"
            labels = ", ".join(lb.get("name", "") for lb in d.get("labels") or [] if isinstance(lb, dict))
            body = (f"{what} #{d.get('number')} in {owner}/{repo}: {d.get('title', '')}\n"
                    + _facts([("State", d.get("state")), ("Opened by", (d.get("user") or {}).get("login")),
                              ("Labels", labels), ("Comments", d.get("comments"))])
                    + f"\n\n{clean_markdown(d.get('body') or '')}"
                    + _comments([((c.get("user") or {}).get("login", "?"), clean_markdown(c.get("body") or ""))
                                 for c in (comments if isinstance(comments, list) else [])]))
            return _result(url, title=f"{d.get('title', '')} · {owner}/{repo}#{d.get('number')}", body=body,
                           handle=f"github.com/{owner}", profile=f"https://github.com/{owner}",
                           posted=_iso(d.get("created_at")), web=web, dest_dir=dest_dir,
                           raw={"forge": "github", "repo": f"{owner}/{repo}", "number": d.get("number")})
        if rest[:2] == ["releases", "tag"] and len(rest) >= 3:
            status, d = _json(web, f"{api}/releases/tags/{quote('/'.join(rest[2:]))}",
                              accept="application/vnd.github+json", headers=self._headers())
            if status != 200 or not isinstance(d, dict):
                return None
            title = f"{d.get('name') or d.get('tag_name')} · {owner}/{repo}"
            return _result(url, title=title, body=f"Release {title}\n\n{clean_markdown(d.get('body') or '')}",
                           handle=f"github.com/{owner}", profile=f"https://github.com/{owner}",
                           posted=_iso(d.get("published_at")), web=web, dest_dir=dest_dir, raw={"forge": "github"})
        if rest and rest[0] not in ("tree",):
            return None
        status, d = _json(web, api, accept="application/vnd.github+json", headers=self._headers())
        if status == 404:
            raise DownloadFailed("That GitHub repository doesn't exist, or it's private.", detail="HTTP 404")
        if status != 200 or not isinstance(d, dict):  # rate limit / outage: read the page instead
            return None
        sub = "/".join(rest[2:]) if rest[:1] == ["tree"] and len(rest) > 2 else ""
        readme = _text(web, f"{api}/readme" + (f"/{quote(sub)}" if sub else ""), accept="application/vnd.github.raw+json",
                       headers=self._headers())
        lic = (d.get("license") or {}).get("spdx_id")
        body = (f"{d.get('full_name')} — {d.get('description') or 'GitHub repository'}\n"
                + _facts([("Stars", d.get("stargazers_count")), ("Forks", d.get("forks_count")),
                          ("Language", d.get("language")), ("Licence", lic if lic and lic != "NOASSERTION" else None),
                          ("Topics", ", ".join(d.get("topics") or [])), ("Homepage", d.get("homepage")),
                          ("Last push", (d.get("pushed_at") or "")[:10]), ("Archived", "yes" if d.get("archived") else None)])
                + (f"\n\nREADME{(' (' + sub + ')') if sub else ''}:\n{clean_markdown(readme)}" if readme else ""))
        return _result(url, title=f"{d.get('full_name')}: {d.get('description')}" if d.get("description") else d.get("full_name"),
                       body=body, handle=f"github.com/{owner}", profile=f"https://github.com/{owner}",
                       name=(d.get("owner") or {}).get("login"), posted=_iso(d.get("created_at")),
                       image=f"https://opengraph.githubassets.com/1/{owner}/{repo}", web=web, dest_dir=dest_dir,
                       raw={"forge": "github", "repo": d.get("full_name"), "stars": d.get("stargazers_count"),
                            "topics": d.get("topics"), "language": d.get("language")})


def _file_result(web, raw_url: str, dest_dir: Path, *, title: str, url: str, handle: str, profile: str):
    """A single file in a repository: read the raw file by its type (a PDF becomes a document, code/markdown text)."""
    result = web.fetch_routed(raw_url, dest_dir, title=title)
    if result.kind == "document" and result.document and result.document.get("format") in ("txt", "md", "csv", "json"):
        if result.document.get("format") == "md":
            result.body_text = clean_markdown(result.body_text or "")
        result.kind, result.document, result.document_path = "web", None, None  # text in a repo reads as a page
        for p in Path(dest_dir).glob("document.*"):
            p.unlink(missing_ok=True)
    result.title = title
    result.uploader_handle, result.creator_url, result.creator_platform = handle, profile, "web"
    result.raw = {**(result.raw or {}), "url": url, "raw_url": raw_url}
    return result


class GitLab:
    """GitLab (gitlab.com and the hosts in pipeline.steps.fetch.gitlab_hosts): project, file, issue, merge request."""
    name = "gitlab"

    def match(self, url, web) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        hosts = [h.lower() for h in web.opt("gitlab_hosts", ["gitlab.com"])]
        path = urlsplit(url).path.strip("/")
        return host in hosts and path.count("/") >= 1 and not path.startswith(("users/", "explore", "help", "-/"))

    def fetch(self, url, web, dest_dir):
        u = urlsplit(url)
        host, path = u.hostname, unquote(u.path.strip("/"))
        project, _, rest = path.partition("/-/")
        project = project.removesuffix(".git")
        api = f"https://{host}/api/v4/projects/{quote(project, safe='')}"
        rest_parts = [p for p in rest.split("/") if p]
        group = project.split("/")[0]
        handle, profile = f"{host}/{group}", f"https://{host}/{group}"
        if rest_parts[:1] == ["blob"] and len(rest_parts) >= 3:
            raw = f"https://{host}/{project}/-/raw/{'/'.join(quote(x) for x in rest_parts[1:])}"
            return _file_result(web, raw, dest_dir, title=f"{'/'.join(rest_parts[2:])} · {project}", url=url,
                                handle=handle, profile=profile)
        if rest_parts[:1] in (["issues"], ["merge_requests"]) and len(rest_parts) >= 2 and rest_parts[1].isdigit():
            kind = rest_parts[0]
            status, d = _json(web, f"{api}/{kind}/{rest_parts[1]}")
            if status == 404:
                raise DownloadFailed("That GitLab issue doesn't exist, or the project is private.", detail="HTTP 404")
            if status != 200 or not isinstance(d, dict):
                return None
            _, notes = _json(web, f"{api}/{kind}/{rest_parts[1]}/notes?sort=asc&per_page={MAX_COMMENTS}")
            what = "Merge request" if kind == "merge_requests" else "Issue"
            body = (f"{what} !{d.get('iid')} in {project}: {d.get('title', '')}\n"
                    + _facts([("State", d.get("state")), ("Opened by", (d.get("author") or {}).get("username")),
                              ("Labels", ", ".join(d.get("labels") or []))])
                    + f"\n\n{clean_markdown(d.get('description') or '')}"
                    + _comments([((n.get("author") or {}).get("username", "?"), clean_markdown(n.get("body") or ""))
                                 for n in (notes if isinstance(notes, list) else []) if not n.get("system")]))
            return _result(url, title=f"{d.get('title', '')} · {project}", body=body, handle=handle, profile=profile,
                           posted=_iso(d.get("created_at")), web=web, dest_dir=dest_dir, raw={"forge": "gitlab"})
        if rest_parts and rest_parts[0] != "tree":
            return None
        status, d = _json(web, api)
        if status == 404:
            raise DownloadFailed("That GitLab project doesn't exist, or it's private.", detail="HTTP 404")
        if status != 200 or not isinstance(d, dict):
            return None
        readme = None
        if d.get("readme_url"):
            readme = _text(web, d["readme_url"].replace("/-/blob/", "/-/raw/"))
        topics = d.get("topics") or d.get("tag_list") or []
        body = (f"{d.get('path_with_namespace')} — {d.get('description') or 'GitLab project'}\n"
                + _facts([("Stars", d.get("star_count")), ("Forks", d.get("forks_count")), ("Topics", ", ".join(topics)),
                          ("Last activity", (d.get("last_activity_at") or "")[:10])])
                + (f"\n\nREADME:\n{clean_markdown(readme)}" if readme else ""))
        name = d.get("name_with_namespace") or project
        return _result(url, title=f"{name}: {d.get('description')}" if d.get("description") else name, body=body,
                       handle=handle, profile=profile, posted=_iso(d.get("created_at")), image=d.get("avatar_url"),
                       web=web, dest_dir=dest_dir, raw={"forge": "gitlab", "repo": project, "stars": d.get("star_count")})


class Gitea:
    """Gitea / Forgejo servers (Codeberg, gitea.com and pipeline.steps.fetch.gitea_hosts): repository, file, issue/PR."""
    name = "gitea"

    def match(self, url, web) -> bool:
        u = urlsplit(url)
        hosts = [h.lower() for h in web.opt("gitea_hosts", ["codeberg.org", "gitea.com"])]
        parts = [p for p in u.path.strip("/").split("/") if p]
        return (u.hostname or "").lower() in hosts and len(parts) >= 2 and parts[0] not in (
            "user", "explore", "api", "assets", "avatars", "repo", "org", "-", "admin", "notifications")

    def fetch(self, url, web, dest_dir):
        u = urlsplit(url)
        host = u.hostname
        parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
        owner, repo, rest = parts[0], parts[1].removesuffix(".git"), parts[2:]
        api = f"https://{host}/api/v1/repos/{owner}/{repo}"
        handle, profile = f"{host}/{owner}", f"https://{host}/{owner}"
        if rest[:1] == ["src"] and len(rest) >= 4 and rest[1] in ("branch", "tag", "commit"):
            raw = f"https://{host}/{owner}/{repo}/raw/{'/'.join(quote(x) for x in rest[1:])}"
            return _file_result(web, raw, dest_dir, title=f"{'/'.join(rest[3:])} · {owner}/{repo}", url=url,
                                handle=handle, profile=profile)
        if rest[:1] in (["issues"], ["pulls"]) and len(rest) >= 2 and rest[1].isdigit():
            status, d = _json(web, f"{api}/issues/{rest[1]}")
            if status == 404:
                raise DownloadFailed("That issue doesn't exist, or the repository is private.", detail="HTTP 404")
            if status != 200 or not isinstance(d, dict):
                return None
            _, comments = _json(web, f"{api}/issues/{rest[1]}/comments")
            what = "Pull request" if d.get("pull_request") or rest[0] == "pulls" else "Issue"
            body = (f"{what} #{d.get('number')} in {owner}/{repo}: {d.get('title', '')}\n"
                    + _facts([("State", d.get("state")), ("Opened by", (d.get("user") or {}).get("login")),
                              ("Labels", ", ".join(lb.get("name", "") for lb in d.get("labels") or [] if isinstance(lb, dict)))])
                    + f"\n\n{clean_markdown(d.get('body') or '')}"
                    + _comments([((c.get("user") or {}).get("login", "?"), clean_markdown(c.get("body") or ""))
                                 for c in (comments if isinstance(comments, list) else [])]))
            return _result(url, title=f"{d.get('title', '')} · {owner}/{repo}#{d.get('number')}", body=body,
                           handle=handle, profile=profile, posted=_iso(d.get("created_at")), web=web,
                           dest_dir=dest_dir, raw={"forge": "gitea"})
        if rest and rest[0] != "src":
            return None
        status, d = _json(web, api)
        if status == 404:
            raise DownloadFailed("That repository doesn't exist, or it's private.", detail="HTTP 404")
        if status != 200 or not isinstance(d, dict):
            return None
        branch = d.get("default_branch") or "main"
        readme = None
        _, listing = _json(web, f"{api}/contents?ref={quote(branch)}")
        if isinstance(listing, list):
            entry = next((e for e in listing if e.get("type") == "file"
                          and re.match(r"readme(\.(md|markdown|txt|rst|org))?$", e.get("name", ""), re.I)), None)
            if entry is not None:
                readme = _text(web, f"{api}/raw/{quote(entry['name'])}?ref={quote(branch)}")
        topics = d.get("topics")
        if topics is None:
            _, t = _json(web, f"{api}/topics")
            topics = (t or {}).get("topics") if isinstance(t, dict) else None
        body = (f"{d.get('full_name')} — {d.get('description') or 'Repository'}\n"
                + _facts([("Stars", d.get("stars_count")), ("Forks", d.get("forks_count")), ("Language", d.get("language")),
                          ("Topics", ", ".join(topics or [])), ("Website", d.get("website")),
                          ("Last update", (d.get("updated_at") or "")[:10]), ("Archived", "yes" if d.get("archived") else None)])
                + (f"\n\nREADME:\n{clean_markdown(readme)}" if readme else ""))
        image = d.get("avatar_url") or (d.get("owner") or {}).get("avatar_url")
        full = d.get("full_name") or f"{owner}/{repo}"
        return _result(url, title=f"{full}: {d.get('description')}" if d.get("description") else full, body=body,
                       handle=handle, profile=profile, name=(d.get("owner") or {}).get("full_name") or None,
                       posted=_iso(d.get("created_at")), image=image or None, web=web, dest_dir=dest_dir,
                       raw={"forge": "gitea", "host": host, "repo": full, "stars": d.get("stars_count")})


# ---------------------------------------------------------------------------------------------------------------
# Papers and reference
# ---------------------------------------------------------------------------------------------------------------

ARXIV_ID = re.compile(r"^/(?:abs|pdf|html)/((?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7}))(v\d+)?(?:\.pdf)?/?$")


def arxiv_id(url: str) -> str | None:
    u = urlsplit(url)
    if (u.hostname or "").lower() not in ("arxiv.org", "www.arxiv.org", "export.arxiv.org"):
        return None
    m = ARXIV_ID.match(u.path)
    return (m.group(1) + (m.group(2) or "")) if m else None


class ArXiv:
    """arXiv papers: title, authors, abstract and categories from the export API, the full text from the PDF."""
    name = "arxiv"

    def match(self, url, web) -> bool:
        return arxiv_id(url) is not None

    def fetch(self, url, web, dest_dir):
        from defusedxml import ElementTree

        pid = arxiv_id(url)
        r = web.api(f"https://export.arxiv.org/api/query?id_list={quote(pid)}")
        if r is None or r.status_code != 200:
            return None
        ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
        try:
            entry = ElementTree.fromstring(r.content).find("a:entry", ns)
        except ElementTree.ParseError:
            return None
        if entry is None or entry.find("a:title", ns) is None:
            raise DownloadFailed("arXiv doesn't know that paper — check the link.", detail=f"arxiv {pid}")
        text = lambda tag: re.sub(r"\s+", " ", (entry.findtext(tag, "", ns) or "")).strip()  # noqa: E731
        title, abstract = text("a:title"), text("a:summary")
        authors = [re.sub(r"\s+", " ", a.findtext("a:name", "", ns)).strip() for a in entry.findall("a:author", ns)]
        cats = [c.get("term") for c in entry.findall("a:category", ns) if c.get("term")]
        published = _iso(text("a:published"))
        head = "\n".join([title, f"Authors: {', '.join(authors)}" if authors else "",
                          f"arXiv:{pid}" + (f" · {', '.join(cats)}" if cats else "")
                          + (f" · {published.date().isoformat()}" if published else ""),
                          "", "Abstract:", abstract]).strip()
        author = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
        extra = {"arxiv_id": pid, "categories": cats, "authors": authors}
        try:
            result = web.fetch_routed(f"https://arxiv.org/pdf/{pid}", dest_dir, title=title, extra=extra)
        except DownloadFailed as e:
            log.info("arxiv %s: full text unavailable (%s); keeping the abstract", pid, e)
            result = None
        if result is not None and result.kind == "document":
            result.body_text = f"{head}\n\nFull text:\n\n{result.body_text}"
            result.title, result.uploader_name, result.posted_at = title, author or result.uploader_name, published
            result.uploader_handle = "arxiv.org"
            if result.document is not None:
                result.document.update(author=author or None, doc_title=title,
                                       published=published.date().isoformat() if published else None)
            result.raw = {**(result.raw or {}), "url": url, **extra}
            return result
        return _result(url, title=title, body=head, handle="arxiv.org", profile="https://arxiv.org", name=author,
                       posted=published, web=web, dest_dir=dest_dir, raw=extra)


class Wikipedia:
    """Wikipedia articles (any language, desktop or mobile links): summary + the full plain-text article."""
    name = "wikipedia"

    def _parts(self, url):
        u = urlsplit(url)
        m = re.match(r"^([a-z][a-z\-]*)\.(?:m\.)?wikipedia\.org$", (u.hostname or "").lower())
        if not m or not u.path.startswith("/wiki/") or len(u.path) <= 6:
            return None
        title = unquote(u.path[6:])
        if ":" in title.split("/")[0] and title.split(":")[0] in ("Special", "File", "Talk", "User", "Category",
                                                                   "Help", "Wikipedia", "Template", "Portal"):
            return None
        return m.group(1), title

    def match(self, url, web) -> bool:
        return self._parts(url) is not None

    def fetch(self, url, web, dest_dir):
        lang, title = self._parts(url)
        base = f"https://{lang}.wikipedia.org"
        status, s = _json(web, f"{base}/api/rest_v1/page/summary/{quote(title.replace(' ', '_'), safe='')}")
        if status == 404:
            raise DownloadFailed("That Wikipedia article doesn't exist — check the link.", detail="HTTP 404")
        if status != 200 or not isinstance(s, dict):
            return None
        page_title = s.get("title") or title.replace("_", " ")
        _, q = _json(web, f"{base}/w/api.php?action=query&prop=extracts&explaintext=1&exsectionformat=wiki"
                          f"&redirects=1&format=json&formatversion=2&titles={quote(page_title)}")
        full = ""
        if isinstance(q, dict):
            pages = (q.get("query") or {}).get("pages") or []
            full = (pages[0].get("extract") or "") if pages else ""
        body = "\n\n".join(x for x in (f"{page_title} — {s.get('description')}" if s.get("description") else page_title,
                                       full.strip() or s.get("extract") or "") if x)
        image = (s.get("originalimage") or s.get("thumbnail") or {}).get("source")
        return _result(url, title=page_title, body=body, handle=f"{lang}.wikipedia.org", profile=base,
                       posted=_iso(s.get("timestamp")), image=image, web=web, dest_dir=dest_dir,
                       raw={"wikipedia": lang, "title": page_title})


# ---------------------------------------------------------------------------------------------------------------
# Google Docs / Slides / Sheets (public "anyone with the link" files only)
# ---------------------------------------------------------------------------------------------------------------

_GOOGLE = re.compile(r"^/(document|presentation|spreadsheets)/d/([A-Za-z0-9_-]{20,})")


class GoogleDocs:
    name = "google"
    EXPORT = {"document": ("export?format=txt", "gdoc", "Doc"), "presentation": ("export/txt", "gslides", "Slides file"),
              "spreadsheets": ("export?format=csv", "gsheet", "Sheet")}

    def match(self, url, web) -> bool:
        u = urlsplit(url)
        return (u.hostname or "").lower() == "docs.google.com" and _GOOGLE.match(u.path) is not None

    def fetch(self, url, web, dest_dir):
        from app.pipeline.fetchers import document_result, filename_from

        u = urlsplit(url)
        m = _GOOGLE.match(u.path)
        kind, fid = m.group(1), m.group(2)
        export, fmt, noun = self.EXPORT[kind]
        target = f"https://docs.google.com/{kind}/d/{fid}/{export}"
        if kind == "spreadsheets":
            gid = parse_qs(u.query).get("gid", [None])[0] or (re.search(r"gid=(\d+)", u.fragment or "") or [None, None])[1]
            if gid:
                target += f"&gid={gid}"
        not_public = DownloadFailed(f"This Google {noun} isn't public. In Google, choose Share › General access › "
                                    "“Anyone with the link”, then tap Retry.", detail="google: login required")
        try:
            r = web._get(target, limit=int(web.opt("max_document_mb", 50)) * 1024 * 1024)
        except DownloadFailed as e:
            if e.detail in ("HTTP 401", "HTTP 403", "HTTP 404"):
                raise not_public from e
            raise
        final = str(getattr(r, "url_final", target))
        ctype = r.headers.get("content-type", "")
        if "accounts.google.com" in final or "html" in ctype:
            raise not_public
        name = filename_from(r, final)
        title = re.sub(r"\.(txt|csv)$", "", name or "", flags=re.I) or None
        return document_result(r.content, fmt, dest_dir, filename=name, origin="link", url=url, title=title,
                               uploader_handle="docs.google.com")


BUILTIN_HOSTS = (GitHub(), GitLab(), Gitea(), ArXiv(), Wikipedia(), GoogleDocs())


@lru_cache
def plugin_hosts() -> tuple:
    out = []
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            obj = ep.load()
            if isinstance(obj, type) or (callable(obj) and not hasattr(obj, "match")):
                obj = obj()
        except Exception:  # noqa: BLE001
            log.exception("host plugin %r failed to load", ep.name)
            continue
        if not (callable(getattr(obj, "match", None)) and callable(getattr(obj, "fetch", None))):
            log.warning("host plugin %r needs match(url, web) and fetch(url, web, dest_dir); skipped", ep.name)
            continue
        out.append(obj)
    return tuple(out)


def host_strategies() -> tuple:
    """Installed plugins first (so they can take over a built-in host), then the built-ins."""
    return plugin_hosts() + BUILTIN_HOSTS
