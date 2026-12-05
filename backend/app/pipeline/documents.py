"""Read documents (PDF, Office, OpenDocument, EPUB, RTF, plain text, CSV, JSON) into text + metadata.

Everything here works on bytes already downloaded or uploaded; `app.pipeline.fetchers.WebFetcher` decides what a link
is (see `classify`) and calls `convert`. Libraries (all MIT/BSD/Apache): pdfminer.six (PDF text, page by page), pypdf
(PDF metadata, encryption), pypdfium2 (first-page preview and scanned-page images), markitdown (DOCX via mammoth, PPTX
via python-pptx, XLSX via pandas/openpyxl, EPUB, CSV), striprtf (RTF). OpenDocument and the Office/EPUB metadata are
read straight from the zip with defusedxml.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.pipeline.fetch import DownloadFailed

log = logging.getLogger("scrollback.documents")

# format -> (label shown in the app, MIME type, file extension)
FORMATS: dict[str, tuple[str, str, str]] = {
    "pdf": ("PDF", "application/pdf", ".pdf"),
    "docx": ("DOCX", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "pptx": ("PPTX", "application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    "xlsx": ("XLSX", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "epub": ("EPUB", "application/epub+zip", ".epub"),
    "odt": ("ODT", "application/vnd.oasis.opendocument.text", ".odt"),
    "odp": ("ODP", "application/vnd.oasis.opendocument.presentation", ".odp"),
    "ods": ("ODS", "application/vnd.oasis.opendocument.spreadsheet", ".ods"),
    "rtf": ("RTF", "application/rtf", ".rtf"),
    "txt": ("TXT", "text/plain", ".txt"),
    "md": ("MD", "text/markdown", ".md"),
    "csv": ("CSV", "text/csv", ".csv"),
    "json": ("JSON", "application/json", ".json"),
    # exports of public Google files (app.pipeline.hosts)
    "gdoc": ("GDOC", "text/plain", ".txt"),
    "gslides": ("GSLIDES", "text/plain", ".txt"),
    "gsheet": ("GSHEET", "text/csv", ".csv"),
}
AUDIO_FORMATS: dict[str, tuple[str, str]] = {  # MIME -> (format, extension)
    "audio/mpeg": ("mp3", ".mp3"), "audio/mp3": ("mp3", ".mp3"), "audio/mp4": ("m4a", ".m4a"),
    "audio/x-m4a": ("m4a", ".m4a"), "audio/m4a": ("m4a", ".m4a"), "audio/aac": ("aac", ".aac"),
    "audio/x-aac": ("aac", ".aac"), "audio/wav": ("wav", ".wav"), "audio/x-wav": ("wav", ".wav"),
    "audio/wave": ("wav", ".wav"), "audio/vnd.wave": ("wav", ".wav"), "audio/ogg": ("ogg", ".ogg"),
    "audio/opus": ("opus", ".opus"), "audio/flac": ("flac", ".flac"), "audio/x-flac": ("flac", ".flac"),
    "audio/webm": ("webm", ".webm"), "audio/amr": ("amr", ".amr"), "audio/aiff": ("aiff", ".aiff"),
    "audio/x-aiff": ("aiff", ".aiff"),
}
AUDIO_EXT = {ext: fmt for fmt, ext in AUDIO_FORMATS.values()} | {".oga": "ogg", ".mpga": "mp3"}
VIDEO_EXT = (".mp4", ".m4v", ".mov", ".webm", ".mkv")
TEXT_TYPES = {"text/plain": "txt", "text/markdown": "md", "text/x-markdown": "md", "text/csv": "csv",
              "text/tab-separated-values": "csv", "application/json": "json", "text/json": "json",
              "application/ld+json": "json", "text/x-rst": "txt", "text/x-python": "txt", "application/x-yaml": "txt",
              "text/yaml": "txt", "application/rtf": "rtf", "text/rtf": "rtf"}
TEXT_EXT = {".txt": "txt", ".text": "txt", ".md": "md", ".markdown": "md", ".mdown": "md", ".csv": "csv", ".tsv": "csv",
            ".json": "json", ".rst": "txt", ".org": "txt", ".log": "txt", ".yaml": "txt", ".yml": "txt", ".toml": "txt",
            ".ini": "txt", ".cfg": "txt", ".tex": "txt", ".py": "txt", ".js": "txt", ".ts": "txt", ".go": "txt",
            ".rs": "txt", ".java": "txt", ".c": "txt", ".h": "txt", ".cpp": "txt", ".rb": "txt", ".sh": "txt",
            ".sql": "txt", ".srt": "txt", ".vtt": "txt"}
DOC_TYPES = {mime: fmt for fmt, (_, mime, _) in FORMATS.items() if not mime.startswith("text/")
             and fmt not in ("gdoc", "gslides", "gsheet", "json")} | {"application/x-pdf": "pdf", "text/rtf": "rtf"}
DOC_EXT = {ext: fmt for fmt, (_, _, ext) in FORMATS.items() if fmt not in ("gdoc", "gslides", "gsheet")}
OLD_OFFICE = ("application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint")
OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

MAX_TEXT_CHARS = 1_500_000   # ~400 dense pages; the rest is cut (search and Ask index all of what's kept)
MAX_PDF_PAGES = 1500
SCANNED_PAGE_IMAGES = 10     # a scanned PDF (no text layer): this many pages become images for OCR


class DocumentError(DownloadFailed):
    """A document we can't read; the message is shown to the owner."""


@dataclass
class Document:
    format: str
    text: str
    title: str | None = None
    author: str | None = None
    published: datetime | None = None
    pages: int | None = None          # pages, slides or sheets (see page_unit)
    page_unit: str = "pages"
    lead_image: bytes | None = None   # JPEG: first page / cover, for the thumbnail
    page_images: list[bytes] = field(default_factory=list)  # JPEGs of scanned pages, read by OCR

    @property
    def label(self) -> str:
        return FORMATS[self.format][0]

    @property
    def mime(self) -> str:
        return FORMATS[self.format][1]

    @property
    def ext(self) -> str:
        return FORMATS[self.format][2]

    @property
    def words(self) -> int:
        return len(re.findall(r"\w+", re.sub(r"\[(Page|Slide) \d+\]", " ", self.text)))


# ---------------------------------------------------------------------------------------------------------------
# What is it?
# ---------------------------------------------------------------------------------------------------------------

def _ext(name: str | None) -> str:
    m = re.search(r"(\.[A-Za-z0-9]{1,9})$", (name or "").split("?")[0].split("#")[0])
    return m.group(1).lower() if m else ""


def looks_like_html(head: bytes) -> bool:
    start = head[:1024].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return start.startswith((b"<!doctype html", b"<html", b"<head", b"<!--")) or b"<html" in start[:300]


def classify(head: bytes, content_type: str | None, name: str | None = None) -> str:
    """What a downloaded body is, from its first bytes, the server's Content-Type and the file name/URL path:
    "html" | "image" | "audio" | "video" | "document" | "old_office" | "unknown". Bytes win over the header (servers
    send PDFs as application/octet-stream and HTML error pages as application/pdf), the header wins over the name."""
    import filetype

    ctype = (content_type or "").split(";")[0].strip().lower()
    ext = _ext(name)
    if head.startswith(b"%PDF") or head.startswith(b"{\\rtf"):
        return "document"
    if head.startswith(OLE2):
        return "old_office"
    if head.startswith(b"PK\x03\x04"):
        if ctype in DOC_TYPES or ext in DOC_EXT or b"[Content_Types].xml" in head[:4096] or b"mimetype" in head[:64]:
            return "document"
    kind = filetype.guess(head[:8192]) if head else None
    if kind is not None:
        if kind.mime.startswith("image/"):
            return "image"
        if kind.mime.startswith("audio/"):
            return "audio"
        if kind.mime.startswith("video/"):
            # .m4a podcasts are MP4 containers; trust an audio header or name over "video/mp4"
            return "audio" if ctype.startswith("audio/") or ext in AUDIO_EXT else "video"
        if kind.mime in DOC_TYPES or kind.mime in ("application/zip", "application/epub+zip"):
            return "document" if (kind.mime != "application/zip" or ext in DOC_EXT or ctype in DOC_TYPES) else "unknown"
    if "html" in ctype or looks_like_html(head):
        return "html"
    if ctype.endswith("xml") or ctype in ("application/rss+xml", "application/atom+xml"):
        return "html"  # trafilatura reads XHTML/feeds as before
    if b"\x00" in head[:4096]:  # binary we don't know
        if ctype.startswith("audio/") or ext in AUDIO_EXT:
            return "audio"
        if ctype.startswith("video/") or ext in VIDEO_EXT:
            return "video"
        return "old_office" if ctype in OLD_OFFICE else "unknown"
    if ctype in TEXT_TYPES or ctype.startswith("text/") or ext in TEXT_EXT:
        return "document"
    if ctype in DOC_TYPES or ext in DOC_EXT:
        return "document"
    if ctype.startswith("audio/"):
        return "audio"
    if ctype.startswith("video/"):
        return "video"
    return "unknown"


def document_format(data: bytes, content_type: str | None = None, name: str | None = None) -> str | None:
    """The FORMATS key of a document body, or None if it isn't one we read."""
    ctype = (content_type or "").split(";")[0].strip().lower()
    ext = _ext(name)
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"{\\rtf"):
        return "rtf"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if "mimetype" in names:
                    mt = z.read("mimetype")[:100].decode("ascii", "ignore").strip()
                    return {"application/epub+zip": "epub", "application/vnd.oasis.opendocument.text": "odt",
                            "application/vnd.oasis.opendocument.presentation": "odp",
                            "application/vnd.oasis.opendocument.spreadsheet": "ods"}.get(mt)
                if "word/document.xml" in names:
                    return "docx"
                if "ppt/presentation.xml" in names:
                    return "pptx"
                if "xl/workbook.xml" in names:
                    return "xlsx"
        except zipfile.BadZipFile:
            return None
        return None
    if b"\x00" in data[:4096]:
        return None
    if ctype in ("application/rtf", "text/rtf"):
        return None  # said RTF but isn't
    if ext in TEXT_EXT and ext not in (".txt", ".text"):
        return TEXT_EXT[ext]
    return TEXT_TYPES.get(ctype) or TEXT_EXT.get(ext) or ("txt" if ctype.startswith("text/") or not ctype else None)


def audio_format(mime: str | None, name: str | None) -> tuple[str, str]:
    """(format, extension) of an audio file; mp3 when nothing says otherwise."""
    mime = (mime or "").split(";")[0].strip().lower()
    if mime in AUDIO_FORMATS:
        return AUDIO_FORMATS[mime]
    ext = _ext(name)
    if ext in AUDIO_EXT:
        return AUDIO_EXT[ext], ext
    return "mp3", ".mp3"


# ---------------------------------------------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------------------------------------------

def convert(data: bytes, fmt: str, filename: str | None = None) -> Document:
    """Read a document. Raises DocumentError (plain words for the owner) when it can't be read."""
    label = FORMATS.get(fmt, (fmt.upper(),))[0]
    reader = _READERS.get(fmt)
    if reader is None:
        raise DocumentError(f"Can't read {label} files yet.")
    try:
        doc = reader(data)
    except DocumentError:
        raise
    except Exception as e:  # noqa: BLE001 — library errors: damaged or unusual files
        log.warning("couldn't read %s (%s): %s", filename or "document", fmt, e)
        raise DocumentError(f"Couldn't read this {label} file — it may be damaged or in an unusual format.",
                            detail=f"{type(e).__name__}: {e}") from e
    doc.text = _tidy(doc.text)[:MAX_TEXT_CHARS]
    if not doc.title and filename:
        stem = re.sub(r"\.[A-Za-z0-9]{1,9}$", "", filename.rsplit("/", 1)[-1]).strip()
        doc.title = re.sub(r"[_]+", " ", stem) or None
    if not doc.text.strip() and not doc.page_images:
        raise DocumentError(f"This {label} file has no text to read.")
    return doc


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t ]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _clean_title(title: str | None) -> str | None:
    t = re.sub(r"\s+", " ", str(title or "")).strip()
    t = re.sub(r"^Microsoft (Word|PowerPoint|Excel) - ", "", t)
    if not t or len(t) > 300 or re.fullmatch(r"(untitled|title|document\d*|slide \d+|presentation\d*)", t, re.I) \
            or re.search(r"\.(docx?|pptx?|xlsx?|pdf|tex|dvi|indd|qxd)$", t, re.I):
        return None
    return t


_TOOL_AUTHORS = {"openpyxl", "python-docx", "python-pptx", "xlsxwriter", "unknown", "administrator", "admin", "user",
                 "author", "owner", "microsoft office user", "windows user", "apache poi"}


def _clean_author(author: str | None) -> str | None:
    a = _clean_title(author)
    return None if not a or a.lower() in _TOOL_AUTHORS else a


def _date(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    s = str(value or "").strip()
    if not s:
        return None
    for candidate in (s.replace("Z", "+00:00"), s[:19], s[:10]):
        try:
            d = datetime.fromisoformat(candidate)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _jpeg(image, max_width: int) -> bytes:
    if image.width > max_width:
        image = image.resize((max_width, max(1, round(image.height * max_width / image.width))))
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=82)
    return out.getvalue()


def render_pdf_pages(data: bytes, pages: list[int], width: int = 900) -> list[bytes]:
    """JPEGs of the given 0-based pages (pypdfium2); [] if rendering isn't available or fails."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return []
    out: list[bytes] = []
    try:
        pdf = pdfium.PdfDocument(data)
        try:
            for i in pages:
                if i >= len(pdf):
                    break
                page = pdf[i]
                scale = width / max(page.get_width(), 1)
                out.append(_jpeg(page.render(scale=scale).to_pil(), width))
        finally:
            pdf.close()
    except Exception as e:  # noqa: BLE001 — a preview is a bonus
        log.info("pdf render failed: %s", e)
    return out


def _pdf(data: bytes) -> Document:
    from pdfminer.high_level import extract_text
    from pdfminer.layout import LAParams
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            ok = reader.decrypt("")
        except Exception:  # noqa: BLE001
            ok = 0
        if not ok:
            raise DocumentError("This PDF is password-protected, so it can't be read. Save an unlocked copy and "
                                "upload that instead.")
    pages = len(reader.pages)
    meta = {}
    try:
        info = reader.metadata or {}
        meta = {"title": info.get("/Title"), "author": info.get("/Author"),
                "date": info.creation_date if hasattr(info, "creation_date") else None}
    except Exception:  # noqa: BLE001 — broken metadata is common; the text still matters
        pass
    raw = extract_text(io.BytesIO(data), laparams=LAParams(), maxpages=MAX_PDF_PAGES)
    parts = []
    for n, page in enumerate(raw.split("\f"), start=1):
        page = re.sub(r"(\w)-\n([a-z])", r"\1\2", page)       # re-join words hyphenated across lines
        page = re.sub(r"(?<![\n])\n(?![\n])", " ", page)       # unwrap lines inside paragraphs
        page = re.sub(r"[ \t]{2,}", " ", page).strip()
        if page:
            parts.append(f"[Page {n}]\n{page}")
    text = "\n\n".join(parts)
    cid = len(re.findall(r"\(cid:\d+\)", text))
    if cid and cid * 8 > len(text):  # fonts without a text mapping: the "text" is glyph ids
        text = ""
    doc = Document(format="pdf", text=text, title=_clean_title(meta.get("title")), author=_clean_author(meta.get("author")),
                   published=_date(meta.get("date")), pages=pages)
    first = render_pdf_pages(data, [0], width=720)
    doc.lead_image = first[0] if first else None
    if len(re.sub(r"\[Page \d+\]|\s", "", text)) < 25 * max(min(pages, 3), 1):  # scanned: no (real) text layer
        doc.page_images = render_pdf_pages(data, list(range(min(pages, SCANNED_PAGE_IMAGES))), width=1400)
        if not doc.page_images:
            raise DocumentError("This PDF is scanned pages without a text layer, and page images couldn't be made "
                                "from it. Try a PDF with selectable text, or upload screenshots of the pages.")
    return doc


def _xml(data: bytes):
    from defusedxml import ElementTree

    return ElementTree.fromstring(data)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _zip_meta(z: zipfile.ZipFile, doc: Document) -> None:
    """Title/author/date from docProps/core.xml and page/slide counts from docProps/app.xml (Office Open XML)."""
    try:
        core = _xml(z.read("docProps/core.xml"))
        vals = {_local(el.tag): (el.text or "").strip() for el in core}
        doc.title = doc.title or _clean_title(vals.get("title"))
        doc.author = doc.author or _clean_author(vals.get("creator"))
        doc.published = doc.published or _date(vals.get("created") or vals.get("modified"))
    except (KeyError, Exception):  # noqa: BLE001
        pass
    try:
        app = {_local(el.tag): (el.text or "").strip() for el in _xml(z.read("docProps/app.xml"))}
        for key in ("Pages", "Slides"):
            if app.get(key, "").isdigit() and int(app[key]) > 0:
                doc.pages, doc.page_unit = int(app[key]), key.lower()
    except (KeyError, Exception):  # noqa: BLE001
        pass


_MD_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")


def _markitdown(data: bytes, fmt: str) -> str:
    from markitdown import MarkItDown, StreamInfo

    _, mime, ext = FORMATS[fmt]
    result = MarkItDown(enable_plugins=False).convert_stream(io.BytesIO(data),
                                                             stream_info=StreamInfo(extension=ext, mimetype=mime))
    text = result.markdown if hasattr(result, "markdown") else result.text_content
    return _MD_IMAGE.sub(lambda m: m.group(1), text or "")


def _office(fmt: str):
    def read(data: bytes) -> Document:
        text = _markitdown(data, fmt)
        doc = Document(format=fmt, text=text)
        if fmt == "pptx":
            doc.text = re.sub(r"<!--\s*Slide number:\s*(\d+)\s*-->", r"[Slide \1]", text)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            _zip_meta(z, doc)
            if fmt == "xlsx":
                doc.pages, doc.page_unit = len([n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]) or None, "sheets"
            if fmt == "pptx" and not doc.pages:
                doc.pages, doc.page_unit = len([n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]) or None, "slides"
        if fmt == "docx" and not doc.title:
            m = re.search(r"^# (.+)$", doc.text, re.M)
            doc.title = _clean_title(m.group(1)) if m else None
        return doc
    return read


def _epub(data: bytes) -> Document:
    text = _markitdown(data, "epub")
    doc = Document(format="epub", text=text)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        try:
            container = _xml(z.read("META-INF/container.xml"))
            opf_path = next(el.get("full-path") for el in container.iter() if _local(el.tag) == "rootfile")
            opf = _xml(z.read(opf_path))
            meta = {}
            for el in opf.iter():
                name = _local(el.tag)
                if name in ("title", "creator", "date") and name not in meta and (el.text or "").strip():
                    meta[name] = el.text.strip()
            doc.title, doc.author, doc.published = _clean_title(meta.get("title")), _clean_author(meta.get("creator")), _date(meta.get("date"))
            cover_id = next((el.get("content") for el in opf.iter() if _local(el.tag) == "meta" and el.get("name") == "cover"), None)
            items = [el for el in opf.iter() if _local(el.tag) == "item"]
            cover = next((el for el in items if cover_id and el.get("id") == cover_id), None) or next(
                (el for el in items if "cover-image" in (el.get("properties") or "")), None)
            if cover is not None and (cover.get("media-type") or "").startswith("image/"):
                base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
                from PIL import Image

                with Image.open(io.BytesIO(z.read(base + cover.get("href")))) as im:
                    doc.lead_image = _jpeg(im, 720)
        except Exception as e:  # noqa: BLE001 — metadata is a bonus
            log.info("epub metadata: %s", e)
    # markitdown puts its own metadata block first; keep it (title/authors are useful context)
    return doc


_ODF_TEXT = {"h", "p", "list-item"}


def _odf(fmt: str):
    def read(data: bytes) -> Document:
        doc = Document(format=fmt, text="")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = _xml(z.read("content.xml"))
            lines: list[str] = []
            slide = 0

            def text_of(el) -> str:
                parts = [el.text or ""]
                for child in el:
                    name = _local(child.tag)
                    if name == "s":
                        parts.append(" " * int(child.get("{urn:oasis:names:tc:opendocument:xmlns:text:1.0}c", "1") or 1))
                    elif name == "tab":
                        parts.append("\t")
                    elif name == "line-break":
                        parts.append("\n")
                    else:
                        parts.append(text_of(child))
                    parts.append(child.tail or "")
                return "".join(parts)

            def walk(el) -> None:
                nonlocal slide
                name = _local(el.tag)
                if name == "page" and fmt == "odp":
                    slide += 1
                    lines.append(f"\n[Slide {slide}]")
                if name == "table" and fmt == "ods":
                    lines.append(f"\n## {el.get('{urn:oasis:names:tc:opendocument:xmlns:table:1.0}name', 'Sheet')}")
                if name == "table-row" and fmt == "ods":
                    cells = [text_of(c).strip() for c in el if _local(c.tag) == "table-cell"]
                    while cells and not cells[-1]:
                        cells.pop()
                    if cells:
                        lines.append(" | ".join(cells))
                    return
                if name in ("h", "p"):
                    t = text_of(el).strip()
                    if t:
                        lines.append(("# " + t) if name == "h" else t)
                    return
                for child in el:
                    walk(child)

            walk(root)
            doc.text = "\n\n".join(lines) if fmt != "ods" else "\n".join(lines)
            if fmt == "odp":
                doc.pages, doc.page_unit = slide or None, "slides"
            try:
                meta = _xml(z.read("meta.xml"))
                for el in meta.iter():
                    name = _local(el.tag)
                    if name == "title" and el.text:
                        doc.title = _clean_title(el.text)
                    elif name in ("initial-creator", "creator") and el.text and not doc.author:
                        doc.author = _clean_author(el.text)
                    elif name == "creation-date" and el.text:
                        doc.published = _date(el.text)
                    elif name == "document-statistic":
                        pc = el.get("{urn:oasis:names:tc:opendocument:xmlns:meta:1.0}page-count")
                        if pc and pc.isdigit() and fmt == "odt":
                            doc.pages = int(pc)
            except KeyError:
                pass
        return doc
    return read


def decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        from charset_normalizer import from_bytes

        best = from_bytes(data).best()
        return str(best) if best is not None else data.decode("latin-1", "replace")


def _rtf(data: bytes) -> Document:
    from striprtf.striprtf import rtf_to_text

    return Document(format="rtf", text=rtf_to_text(decode_text(data), errors="ignore"))


def _text(fmt: str):
    def read(data: bytes) -> Document:
        text = decode_text(data)
        doc = Document(format=fmt, text=text)
        if fmt == "md":
            m = re.search(r"^#\s+(.+)$", text, re.M)
            doc.title = _clean_title(m.group(1).strip("# ")) if m else None
        elif fmt == "csv":
            try:
                doc.text = _markitdown(data, "csv") if len(data) < 2_000_000 else text
            except Exception:  # noqa: BLE001 — the raw CSV is still readable
                doc.text = text
        elif fmt == "json" and len(data) < 500_000:
            import json

            try:
                doc.text = json.dumps(json.loads(text), indent=1, ensure_ascii=False)
            except ValueError:
                pass
        return doc
    return read


_READERS = {"pdf": _pdf, "docx": _office("docx"), "pptx": _office("pptx"), "xlsx": _office("xlsx"), "epub": _epub,
            "odt": _odf("odt"), "odp": _odf("odp"), "ods": _odf("ods"), "rtf": _rtf, "txt": _text("txt"),
            "md": _text("md"), "csv": _text("csv"), "json": _text("json"), "gdoc": _text("gdoc"),
            "gslides": _text("gslides"), "gsheet": _text("gsheet")}


def describe(doc: Document, *, size: int | None, filename: str | None, path: str | None, origin: str) -> dict:
    """What's stored on the item (features.document) and shown on its page."""
    return {"format": doc.format, "label": doc.label, "mime": doc.mime, "pages": doc.pages, "page_unit": doc.page_unit,
            "words": doc.words or None, "author": doc.author, "doc_title": doc.title,
            "published": doc.published.date().isoformat() if doc.published else None, "size_bytes": size,
            "filename": filename, "path": path, "origin": origin, "scanned": bool(doc.page_images) or None}
