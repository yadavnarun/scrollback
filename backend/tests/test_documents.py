"""Documents, audio files, host strategies, JS-only pages and long documents."""
import json
import subprocess
from pathlib import Path

import httpx
import pytest

from app.pipeline import documents as docs
from app.pipeline.fetch import DownloadFailed
from app.pipeline.fetchers import StoredFileFetcher, WebFetcher
from tests.docfixtures import RTF, make_docx, make_epub, make_odf, make_pdf, make_pptx, make_xlsx

PAGES = ["Introduction. Attention spans were measured in 120 students across three lecture formats. " * 4,
         "Results. Attention fell by 40 percent after eight minutes of passive listening. " * 4,
         "Discussion. Short retrieval quizzes restored attention to baseline within a minute. " * 4]


def client(routes: dict):
    def handler(req: httpx.Request):
        for prefix, resp in routes.items():
            if str(req.url).startswith(prefix):
                return resp(req) if callable(resp) else resp
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


# ---------------------------------------------------------------------------------------------------------------
# Reading documents
# ---------------------------------------------------------------------------------------------------------------

def test_pdf_text_by_page_with_metadata_and_preview():
    doc = docs.convert(make_pdf(PAGES), "pdf", "paper.pdf")
    assert doc.pages == 3 and doc.title == "A Tiny Paper" and doc.author == "Ada Lovelace"
    assert doc.published.year == 2024
    assert "[Page 1]\nIntroduction." in doc.text and "[Page 3]\nDiscussion." in doc.text
    assert "\n" not in doc.text.split("[Page 2]\n")[1].split("\n\n")[0]  # wrapped lines joined into a paragraph
    assert doc.lead_image and doc.lead_image[:2] == b"\xff\xd8"  # first page rendered as a JPEG
    assert not doc.page_images and doc.words > 100


def test_pdf_without_text_layer_becomes_page_images_for_ocr():
    doc = docs.convert(make_pdf(["", ""]), "pdf", "scan.pdf")
    assert len(doc.page_images) == 2 and doc.text == ""


@pytest.mark.parametrize("fmt,data,expect,title,author,pages", [
    ("docx", make_docx(["Bugs are moths in relays.", "COBOL was designed for business."]), "COBOL was designed",
     "Field Notes", "Grace Hopper", 3),
    ("pptx", make_pptx([("Revenue", "Revenue grew 12% in Q3"), ("Risks", "Supply chain delays")]), "[Slide 2]",
     "Quarterly Review", "Katherine Johnson", 2),
    ("xlsx", make_xlsx([["Item", "Cost"], ["Rent", 1200]]), "| Rent | 1200 |", None, None, 2),
    ("epub", make_epub([("Chapter One", "It was a dark and stormy night in Geneva.")]), "stormy night",
     "The Little Book", "Mary Shelley", None),
    ("odt", make_odf("odt", ["Frequency hopping spreads signals."]), "Frequency hopping", "Open Notes", "Hedy Lamarr", 2),
    ("odp", make_odf("odp", ["First slide", "Second slide"]), "[Slide 2]", "Open Notes", "Hedy Lamarr", 2),
    ("rtf", RTF, "tea cools faster", None, None, None),
    ("md", b"# Shipping Notes\n\nShip small changes daily.\n", "Ship small changes", "Shipping Notes", None, None),
    ("csv", b"name,score\nada,10\n", "ada", None, None, None),
    ("json", b'{"tip": "hydrate"}', '"tip": "hydrate"', None, None, None),
])
def test_formats(fmt, data, expect, title, author, pages):
    assert docs.document_format(data, None, f"file.{fmt}") == fmt
    doc = docs.convert(data, fmt, f"file.{fmt}")
    assert expect in doc.text
    if title:
        assert doc.title == title
    assert doc.author == author  # tool names (openpyxl…) are not authors
    assert doc.pages == pages


def test_tool_names_are_not_authors():
    assert docs.convert(make_xlsx([["a"]]), "xlsx", None).author is None


def test_encrypted_or_broken_documents_fail_in_plain_words():
    with pytest.raises(DownloadFailed, match="damaged"):
        docs.convert(b"%PDF-1.4 garbage", "pdf", "x.pdf")
    with pytest.raises(DownloadFailed, match="no text"):
        docs.convert(b"   ", "txt", "x.txt")


def test_classify_by_bytes_then_header_then_name():
    pdf = make_pdf(["hello world " * 20])
    assert docs.classify(pdf[:8192], "application/octet-stream", "download") == "document"
    assert docs.classify(b"<!doctype html><html>", "application/pdf", "x.pdf") == "html"  # error page sent as PDF
    assert docs.classify(make_docx(["x"])[:8192], "application/octet-stream", "notes.docx") == "document"
    assert docs.classify(b"ID3\x04\x00" + b"\x00" * 100, "application/octet-stream", "ep1") == "audio"
    assert docs.classify(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 50, "application/msword", "a.doc") == "old_office"
    assert docs.classify(b"just some notes", "text/plain", "notes") == "document"
    assert docs.classify(b"\x00\x01\x02", "application/octet-stream", "blob") == "unknown"


# ---------------------------------------------------------------------------------------------------------------
# Links: routed by their real content type
# ---------------------------------------------------------------------------------------------------------------

def test_pdf_link_becomes_a_document_with_its_original_kept(tmp_path):
    pdf = make_pdf(PAGES)
    http = client({"https://example.com/paper": httpx.Response(200, content=pdf, headers={
        "content-type": "application/octet-stream", "content-disposition": 'attachment; filename="study.pdf"'})})
    r = WebFetcher(http).download("https://example.com/paper", tmp_path, None)
    assert r.kind == "document" and r.title == "A Tiny Paper" and r.uploader_name == "Ada Lovelace"
    assert r.document["format"] == "pdf" and r.document["pages"] == 3 and r.document["filename"] == "study.pdf"
    assert r.document_path.read_bytes() == pdf and r.thumb_path.exists()
    assert "[Page 2]" in r.body_text and r.uploader_handle == "example.com"


def test_docx_link_and_text_link(tmp_path):
    http = client({"https://example.com/notes.docx": httpx.Response(200, content=make_docx(["Moths in relays."]), headers={
        "content-type": docs.FORMATS["docx"][1]}),
        "https://example.com/README.md": httpx.Response(200, text="# Readme\n\nInstall with uv.\n", headers={
            "content-type": "text/plain; charset=utf-8"})})
    w = WebFetcher(http)
    assert w.download("https://example.com/notes.docx", tmp_path, None).document["format"] == "docx"
    r = w.download("https://example.com/README.md", tmp_path, None)
    assert r.kind == "document" and r.document["format"] == "md" and r.title == "Readme"


def test_audio_link_is_streamed_to_disk_for_transcription(tmp_path):
    audio = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 2000
    http = client({"https://pod.example.com/ep1.mp3": httpx.Response(200, content=audio, headers={"content-type": "audio/mpeg"})})
    r = WebFetcher(http).download("https://pod.example.com/ep1.mp3", tmp_path, None)
    assert r.kind == "audio" and r.video_path.name == "source_audio.mp3" and r.video_path.read_bytes() == audio
    assert r.audio["label"] == "MP3" and r.title == "ep1"


def test_too_large_and_unsupported_files_are_explained(tmp_path):
    big = httpx.Response(200, headers={"content-type": "application/pdf", "content-length": str(60 * 1024 * 1024)},
                         stream=httpx.ByteStream(b"%PDF-1.4"))
    http = client({"https://example.com/big.pdf": big,
                   "https://example.com/old.doc": httpx.Response(200, content=docs.OLE2 + b"\x00" * 100,
                                                                headers={"content-type": "application/msword"}),
                   "https://example.com/app.exe": httpx.Response(200, content=b"MZ\x90\x00\x03" + b"\x00" * 100,
                                                                headers={"content-type": "application/x-msdownload"})})
    w = WebFetcher(http)
    with pytest.raises(DownloadFailed, match="too large.*50 MB"):
        w.download("https://example.com/big.pdf", tmp_path, None)
    with pytest.raises(DownloadFailed, match=r"\.docx"):
        w.download("https://example.com/old.doc", tmp_path, None)
    with pytest.raises(DownloadFailed, match="Can't read"):
        w.download("https://example.com/app.exe", tmp_path, None)


JS_APP = "<html><head><script src=/a.js></script></head><body><div id=\"root\"></div><noscript>You need to enable JavaScript to run this app.</noscript></body></html>"


def test_js_page_explains_render_js(tmp_path):
    http = client({"https://spa.example.com/": httpx.Response(200, text=JS_APP, headers={"content-type": "text/html"})})
    with pytest.raises(DownloadFailed, match="render_js: auto") as e:
        WebFetcher(http).download("https://spa.example.com/", tmp_path, None)
    assert e.value.detail == "thin page: needs JavaScript"


def test_js_page_rendered_when_auto(tmp_path, monkeypatch):
    from app.pipeline import fetchers
    from app.pipeline.registry import FetchOptions
    from tests.test_fetchers import ARTICLE

    http = client({"https://spa.example.com/": httpx.Response(200, text=JS_APP, headers={"content-type": "text/html"})})
    w = WebFetcher(http, FetchOptions(render_js="auto"))
    monkeypatch.setattr(fetchers, "playwright_available", lambda: False)
    with pytest.raises(DownloadFailed, match="Playwright isn't installed"):
        w.download("https://spa.example.com/", tmp_path, None)
    monkeypatch.setattr(fetchers, "playwright_available", lambda: True)
    monkeypatch.setattr(fetchers, "render_page", lambda url, timeout_s: (ARTICLE, url))
    r = w.download("https://spa.example.com/", tmp_path, None)
    assert r.kind == "web" and "Antonine Plague" in r.body_text


def test_login_and_paywall_pages_say_so(tmp_path):
    login = "<html><body><form><input type=password name=p></form></body></html>"
    paywall = "<html><body><p>Subscribe to continue reading.</p></body></html>"
    http = client({"https://a.example.com/": httpx.Response(200, text=login, headers={"content-type": "text/html"}),
                   "https://b.example.com/": httpx.Response(200, text=paywall, headers={"content-type": "text/html"})})
    with pytest.raises(DownloadFailed, match="needs a login"):
        WebFetcher(http).download("https://a.example.com/", tmp_path, None)
    with pytest.raises(DownloadFailed, match="paywall"):
        WebFetcher(http).download("https://b.example.com/", tmp_path, None)


def test_render_js_accepts_yaml_off():
    from app.pipeline.registry import FetchOptions

    assert FetchOptions(render_js=False).render_js == "off" and FetchOptions(render_js=True).render_js == "auto"


# ---------------------------------------------------------------------------------------------------------------
# Hosts with APIs
# ---------------------------------------------------------------------------------------------------------------

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_github_repo_through_the_api(tmp_path):
    repo = {"full_name": "acme/rocket", "description": "Tiny rockets", "stargazers_count": 1234, "forks_count": 5,
            "language": "Rust", "topics": ["rockets", "space"], "license": {"spdx_id": "MIT"}, "owner": {"login": "acme"},
            "created_at": "2020-01-02T00:00:00Z", "pushed_at": "2026-11-01T00:00:00Z"}
    seen = []

    def api(req):
        seen.append(req.headers.get("user-agent"))
        return httpx.Response(200, json=repo)
    http = client({"https://api.github.com/repos/acme/rocket/readme": httpx.Response(200, text="# Rocket\n\n[![ci](b.svg)](x)\nLaunch with `rocket go`."),
                   "https://api.github.com/repos/acme/rocket": api,
                   "https://opengraph.githubassets.com/": httpx.Response(200, content=PNG, headers={"content-type": "image/png"})})
    r = WebFetcher(http).download("https://github.com/acme/rocket", tmp_path, None)
    assert r.kind == "web" and r.title == "acme/rocket: Tiny rockets"
    assert "Stars: 1,234" in r.body_text and "Topics: rockets, space" in r.body_text and "Licence: MIT" in r.body_text
    assert "Launch with `rocket go`." in r.body_text and "ci" not in r.body_text.split("README:")[1]  # badge removed
    assert r.uploader_handle == "github.com/acme" and r.creator_url == "https://github.com/acme"
    assert len(r.image_paths) == 1 and "Scrollback" in seen[0]  # an honest API client


def test_github_rate_limit_falls_back_to_the_page(tmp_path):
    from tests.test_fetchers import ARTICLE

    http = client({"https://api.github.com/": httpx.Response(403, json={"message": "API rate limit exceeded"}),
                   "https://github.com/acme/rocket": httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html"})})
    r = WebFetcher(http).download("https://github.com/acme/rocket", tmp_path, None)
    assert "Antonine Plague" in r.body_text


def test_github_missing_repo_and_issue(tmp_path):
    http = client({"https://api.github.com/repos/acme/gone": httpx.Response(404, json={}),
                   "https://api.github.com/repos/acme/rocket/issues/7/comments": httpx.Response(200, json=[
                       {"user": {"login": "bob"}, "body": "Same here on macOS."}]),
                   "https://api.github.com/repos/acme/rocket/issues/7": httpx.Response(200, json={
                       "number": 7, "title": "Crash on launch", "state": "open", "user": {"login": "amy"},
                       "body": "Steps: run `rocket go`.", "labels": [{"name": "bug"}], "created_at": "2026-01-01T00:00:00Z"})})
    w = WebFetcher(http)
    with pytest.raises(DownloadFailed, match="doesn't exist"):
        w.download("https://github.com/acme/gone", tmp_path, None)
    r = w.download("https://github.com/acme/rocket/issues/7", tmp_path, None)
    assert "Issue #7 in acme/rocket: Crash on launch" in r.body_text and "bob: Same here" in r.body_text


def test_codeberg_repo_through_the_gitea_api(tmp_path):
    http = client({"https://codeberg.org/api/v1/repos/Misom/FindMyWeb/contents": httpx.Response(200, json=[
                       {"type": "file", "name": "README.md"}, {"type": "dir", "name": "src"}]),
                   "https://codeberg.org/api/v1/repos/Misom/FindMyWeb/raw/README.md": httpx.Response(200, text="# FindMyWeb\nTrackers you own."),
                   "https://codeberg.org/api/v1/repos/Misom/FindMyWeb/topics": httpx.Response(200, json={"topics": ["findmy"]}),
                   "https://codeberg.org/api/v1/repos/Misom/FindMyWeb": httpx.Response(200, json={
                       "full_name": "Misom/FindMyWeb", "description": "", "stars_count": 15, "language": "Python",
                       "default_branch": "main", "owner": {"login": "Misom"}})})
    r = WebFetcher(http).download("https://codeberg.org/Misom/FindMyWeb", tmp_path, None)
    assert r.title == "Misom/FindMyWeb" and "Trackers you own." in r.body_text and "Topics: findmy" in r.body_text
    assert r.uploader_handle == "codeberg.org/Misom"


def test_gitlab_project(tmp_path):
    http = client({"https://gitlab.com/api/v4/projects/group%2Fsub%2Fproj": httpx.Response(200, json={
                       "path_with_namespace": "group/sub/proj", "name_with_namespace": "Group / Sub / Proj",
                       "description": "CI tools", "star_count": 3, "topics": ["ci"],
                       "readme_url": "https://gitlab.com/group/sub/proj/-/blob/main/README.md"}),
                   "https://gitlab.com/group/sub/proj/-/raw/main/README.md": httpx.Response(200, text="Run the pipeline.")})
    r = WebFetcher(http).download("https://gitlab.com/group/sub/proj", tmp_path, None)
    assert r.title == "Group / Sub / Proj: CI tools" and "Run the pipeline." in r.body_text


ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><title>Attention Is
 All You Need</title><summary>We propose the Transformer.</summary><published>2017-06-12T17:57:34Z</published>
<author><name>Ashish Vaswani</name></author><author><name>Noam Shazeer</name></author>
<category term="cs.CL"/></entry></feed>"""


def test_arxiv_metadata_plus_pdf_full_text(tmp_path):
    http = client({"https://export.arxiv.org/api/query": httpx.Response(200, text=ATOM),
                   "https://arxiv.org/pdf/1706.03762": httpx.Response(200, content=make_pdf(PAGES), headers={
                       "content-type": "application/pdf"})})
    r = WebFetcher(http).download("https://arxiv.org/abs/1706.03762", tmp_path, None)
    assert r.kind == "document" and r.title == "Attention Is All You Need"
    assert r.body_text.startswith("Attention Is All You Need\nAuthors: Ashish Vaswani, Noam Shazeer")
    assert "Abstract:\nWe propose the Transformer." in r.body_text and "[Page 3]" in r.body_text
    assert r.document["arxiv_id"] == "1706.03762" and r.uploader_name == "Ashish Vaswani, Noam Shazeer"


def test_arxiv_without_pdf_keeps_the_abstract(tmp_path):
    http = client({"https://export.arxiv.org/api/query": httpx.Response(200, text=ATOM)})
    r = WebFetcher(http).download("https://arxiv.org/pdf/1706.03762v7", tmp_path, None)
    assert r.kind == "web" and "We propose the Transformer." in r.body_text


def test_wikipedia_summary_and_full_text(tmp_path):
    http = client({"https://en.wikipedia.org/api/rest_v1/page/summary/Ada_Lovelace": httpx.Response(200, json={
                       "title": "Ada Lovelace", "description": "English mathematician", "extract": "Short.",
                       "timestamp": "2026-11-18T12:08:56Z"}),
                   "https://en.wikipedia.org/w/api.php": httpx.Response(200, json={"query": {"pages": [
                       {"extract": "Augusta Ada King was a mathematician.\n\n== Legacy ==\nAda Lovelace Day."}]}})})
    r = WebFetcher(http).download("https://en.m.wikipedia.org/wiki/Ada_Lovelace", tmp_path, None)
    assert r.title == "Ada Lovelace" and "== Legacy ==" in r.body_text and r.uploader_handle == "en.wikipedia.org"


def test_google_doc_public_and_private(tmp_path):
    fid = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123"
    http = client({f"https://docs.google.com/document/d/{fid}/export": httpx.Response(200, text="Plan: ship weekly.\nReview Fridays.", headers={
                       "content-type": "text/plain", "content-disposition": "attachment; filename*=UTF-8''Team%20Plan.txt"}),
                   "https://docs.google.com/presentation/d/": httpx.Response(302, headers={"location": "https://accounts.google.com/login"}),
                   "https://accounts.google.com/": httpx.Response(200, text="<html>Sign in</html>", headers={"content-type": "text/html"})})
    r = WebFetcher(http).download(f"https://docs.google.com/document/d/{fid}/edit?usp=sharing", tmp_path, None)
    assert r.kind == "document" and r.title == "Team Plan" and r.document["label"] == "GDOC" and "ship weekly" in r.body_text
    with pytest.raises(DownloadFailed, match="isn't public"):
        WebFetcher(http).download(f"https://docs.google.com/presentation/d/{fid}/edit", tmp_path, None)


def test_same_paper_or_doc_dedupes():
    from app.sources import parse_source

    assert parse_source("https://arxiv.org/pdf/1706.03762v7.pdf").key == parse_source("https://arxiv.org/abs/1706.03762v7").key
    a = parse_source("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit?usp=sharing")
    assert a.key == parse_source("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/view").key


# ---------------------------------------------------------------------------------------------------------------
# Long documents
# ---------------------------------------------------------------------------------------------------------------

def _long_text(pages=120, per=900):
    return "\n\n".join(f"[Page {n}]\n" + f"Finding {n}: the effect size on page {n} was {n / 10:.1f}. " * (per // 45)
                       for n in range(1, pages + 1))


def test_split_parts_is_bounded_and_labelled():
    from app.pipeline.understand import split_parts

    text = _long_text()
    parts = split_parts(text, 8, 40_000)
    assert len(parts) == 8 and parts[0]["where"].startswith("pp. 1–") and parts[-1]["where"].endswith("–120")
    assert sum(len(p["text"]) for p in parts) >= len(text) - 2 * 120  # nothing dropped when parts fit (only edge spaces)
    tight = split_parts(text, 4, 5000)
    assert len(tight) == 4 and all(len(p["text"]) <= 5000 + 60 for p in tight)
    plain = split_parts("word " * 50_000, 5, 100_000)  # no breaks at all: hard windows
    assert len(plain) == 5 and plain[2]["where"] == "part 3 of 5"


class PartAnalyzer:
    uses_long_documents = True

    def __init__(self):
        from tests.fakes import FakeAnalyzer

        self.inner, self.parts = FakeAnalyzer(), []

    def summarize_part(self, *, text, index, total, where, title, kind, max_points=6, timeout=None):
        from app.pipeline.understand import PartNotes

        self.parts.append((index, total, where, len(text)))
        return PartNotes(summary=f"Part {index} covers {where}.", points=[f"Effect grows ({where.split('–')[0]})"])

    def analyze(self, **kw):
        return self.inner.analyze(**kw)


def test_long_document_is_summarised_in_bounded_parts_and_cached(db_session, tmp_path):
    from app.models import Reel
    from app.pipeline.registry import UnderstandOptions
    from app.pipeline.understand import understand_step
    from app.storage import Storage

    r = Reel(kind="document", source_key="doc:long", status="processing", body_text=_long_text(),
             source_title="Big Report", features={"document": {"pages": 120, "page_unit": "pages"}})
    db_session.add(r)
    db_session.flush()
    a = PartAnalyzer()
    opts = UnderstandOptions(max_chunks=6, chunk_chars=10_000)
    understand_step(db_session, r, Storage(tmp_path), a, options=opts)
    assert len(a.parts) == 6 and a.parts[0][:3] == (1, 6, a.parts[0][2]) and a.parts[0][2].startswith("pp. 1–")
    sent = a.inner.last_kwargs
    assert sent["long_document"] == {"parts": 6, "pages": 120, "page_unit": "pages", "chars": len(r.body_text)}
    assert sent["body_text"].startswith("Opening:\n[Page 1]") and "Part 6 (pp." in sent["body_text"]
    assert len(sent["body_text"]) < 20_000
    assert len(r.features["long_doc"]["parts"]) == 6 and r.title
    understand_step(db_session, r, Storage(tmp_path), a, options=opts, feedback="fix it")  # the fact-check re-write
    assert len(a.parts) == 6  # part notes reused, no new AI calls


def test_short_items_are_unchanged_and_plain_analyzers_get_the_opening(db_session, tmp_path):
    from app.models import Reel
    from app.pipeline.understand import understand_step
    from app.storage import Storage
    from tests.fakes import FakeAnalyzer

    short = Reel(kind="web", source_key="web:short", status="processing", body_text="Short article. " * 50)
    big = Reel(kind="document", source_key="doc:big2", status="processing", body_text=_long_text())
    db_session.add_all([short, big])
    db_session.flush()
    a = FakeAnalyzer()
    understand_step(db_session, short, Storage(tmp_path), a)
    assert a.last_kwargs["body_text"] == short.body_text and "long_document" not in a.last_kwargs
    understand_step(db_session, big, Storage(tmp_path), a)
    assert len(a.last_kwargs["body_text"]) == 60_000 and "long_doc" not in (big.features or {})


def test_part_prompt_renders_and_long_prompt_cites_pages():
    from app.prompts import render
    from app.pipeline.understand import build_prompt

    p = render("understand_part", text="[Page 3]\nx", index=2, total=5, where="pp. 3–9", title="T",
               kind_label="document", max_points=6)
    assert "part 2 of 5" in p and "(p. 12)" in p
    lp = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                      existing_topics=[], kind="document", body_text="Opening: …",
                      long_document={"parts": 5, "pages": 100, "page_unit": "pages", "chars": 400000})
    assert "100 pages" in lp and "Cover the whole document" in lp


def test_index_covers_the_whole_long_document(db_session):
    from sqlalchemy import func, select

    from app.models import Chunk, Reel
    from app.pipeline.index import index_step
    from tests.fakes import FakeEmbedder

    text = _long_text(pages=60)
    r = Reel(kind="document", source_key="doc:index", status="ready", body_text=text, title="Report")
    db_session.add(r)
    db_session.flush()
    index_step(db_session, r, FakeEmbedder())
    n = db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.reel_id == r.id, Chunk.kind == "body"))
    assert n >= len(text) // 800
    last = db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.reel_id == r.id,
                                                                         Chunk.text.contains("page 60 was 6.0")))
    assert last >= 1  # the end of the document is searchable, not just the first N characters


# ---------------------------------------------------------------------------------------------------------------
# Uploads and the pipeline end to end (with fakes)
# ---------------------------------------------------------------------------------------------------------------

def _deps(tmp_path):
    from tests.fakes import make_deps

    web = WebFetcher(client({}))
    stored = StoredFileFetcher(web)
    return make_deps(tmp_path, fetchers={"document": stored, "audio": stored, "web": web})


def test_upload_docx_then_process(authed, db_session, tmp_path, monkeypatch):
    from app.config import get_settings
    from app.models import Reel
    from app.pipeline.steps import process_reel

    data = make_docx(["Bugs are moths in relays.", "COBOL was designed for business."])
    r = authed.post("/api/reels/upload", files={"file": ("Field Notes.docx", data, "application/octet-stream")})
    assert r.status_code == 201, r.text
    item = db_session.get(Reel, r.json()["id"])
    assert item.kind == "document" and item.source_key.startswith("doc:")
    folder = Path(get_settings().data_dir) / "reels" / str(item.id)
    assert (folder / "upload.docx").read_bytes() == data
    assert json.loads((folder / "upload.json").read_text())["filename"] == "Field Notes.docx"
    deps = _deps(Path(get_settings().data_dir))
    process_reel(db_session, item.id, deps)
    db_session.refresh(item)
    assert item.status == "ready", item.error_detail
    assert item.source_title == "Field Notes" and "COBOL" in item.body_text
    doc = authed.get(f"/api/reels/{item.id}").json()
    assert doc["file_type"] == "DOCX" and doc["document"]["pages"] == 3 and doc["document"]["origin"] == "upload"
    assert doc["document"]["url"] == f"/media/{item.id}/document" and doc["audio_url"] is None
    f = authed.get(doc["document"]["url"])
    from urllib.parse import unquote

    assert f.status_code == 200 and f.content == data and "Field Notes.docx" in unquote(f.headers["content-disposition"])
    assert authed.get(f"{doc['document']['url']}?download=1").headers["content-disposition"].startswith("attachment")


def test_upload_rejects_old_office_and_broken_pdf(authed):
    r = authed.post("/api/reels/upload", files={"file": ("a.doc", docs.OLE2 + b"\x00" * 600, "application/msword")})
    assert r.status_code == 415 and ".docx" in r.json()["detail"]
    r = authed.post("/api/reels/upload", files={"file": ("a.pdf", b"%PDF-1.4 " * 40, "application/pdf")})
    assert r.status_code == 415 and "damaged" in r.json()["detail"]


def test_document_upload_size_limit(authed, monkeypatch):
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("PIPELINE__STEPS__FETCH__MAX_DOCUMENT_MB", "1")
    try:
        r = authed.post("/api/reels/upload", files={"file": ("big.txt", b"a" * (1024 * 1024 + 10), "text/plain")})
        assert r.status_code == 413 and "1 MB" in r.json()["detail"]
    finally:
        get_settings.cache_clear()


def test_upload_audio_then_process_skips_visual_and_craft(authed, db_session, tmp_path):
    from app.config import get_settings
    from app.models import Reel
    from app.pipeline.steps import item_steps, process_reel

    wav = tmp_path / "memo.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2",
                    "-metadata", "title=Standup memo", "-metadata", "artist=Sam", str(wav)], check=True)
    r = authed.post("/api/reels/upload", files={"file": ("memo.wav", wav.read_bytes(), "application/octet-stream")})
    assert r.status_code == 201, r.text
    item = db_session.get(Reel, r.json()["id"])
    assert item.kind == "audio" and item.video_path.endswith("upload.wav")
    deps = _deps(Path(get_settings().data_dir))
    process_reel(db_session, item.id, deps)
    db_session.refresh(item)
    assert item.status == "ready", item.error_detail
    assert item.source_title == "Standup memo" and deps.transcriber.calls == 1 and item.frames_dir is None
    assert item.video_path.endswith("upload.wav")  # kept as it is (no 480p transcode)
    detail = authed.get(f"/api/reels/{item.id}").json()
    assert detail["file_type"] == "WAV" and detail["audio_url"] == f"/media/{item.id}/video" and detail["video_url"] is None
    assert "visual" in item_steps("audio")  # listed, but skipped for audio (applies_to)


def test_web_link_that_is_a_pdf_becomes_a_document_item(db_session, tmp_path):
    from app.models import Reel
    from app.pipeline.steps import process_reel
    from tests.fakes import make_deps

    pdf = make_pdf(PAGES)
    web = WebFetcher(client({"https://example.com/study": httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})}))
    deps = make_deps(tmp_path, fetchers={"web": web, "document": StoredFileFetcher(web)})
    r = Reel(kind="web", source_key="web:example.com/study", url="https://example.com/study", status="queued",
             current_step="fetch")
    db_session.add(r)
    db_session.flush()
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and r.kind == "document", r.error_detail
    assert r.features["document"]["path"].endswith("document.pdf") and r.thumb_path.endswith("cover.jpg")
    assert r.creator.handle == "example.com" and r.creator.platform == "web"


def test_turned_off_document_source_refuses_the_link(db_session, tmp_path, monkeypatch):
    from app.config import get_settings
    from app.models import Reel
    from app.pipeline.steps import process_reel
    from tests.fakes import make_deps

    monkeypatch.setenv("SOURCES__DOCUMENT__ENABLED", "false")
    get_settings.cache_clear()
    try:
        web = WebFetcher(client({"https://example.com/s.pdf": httpx.Response(200, content=make_pdf(PAGES))}))
        deps = make_deps(tmp_path, fetchers={"web": web})
        r = Reel(kind="web", source_key="web:example.com/s.pdf", url="https://example.com/s.pdf", status="queued",
                 current_step="fetch")
        db_session.add(r)
        db_session.flush()
        process_reel(db_session, r.id, deps)
        db_session.refresh(r)
        assert r.status == "failed" and "saving documents is turned off" in r.error and r.kind == "web"
    finally:
        get_settings.cache_clear()
