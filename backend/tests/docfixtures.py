"""Tiny documents generated in tests (no binary fixtures checked in): PDF, DOCX, PPTX, XLSX, EPUB, ODT, ODP, RTF."""
import io
import textwrap
import zipfile


def _esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[str], title: str | None = "A Tiny Paper", author: str | None = "Ada Lovelace") -> bytes:
    """A valid multi-page PDF with real (Helvetica) text, written by hand."""
    n = len(pages)
    page_ids = [4 + 2 * i for i in range(n)]
    objs = {1: "<< /Type /Catalog /Pages 2 0 R >>",
            2: f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {n} >>",
            3: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"}
    for i, text in enumerate(pages):
        lines = [ln for para in text.split("\n") for ln in (textwrap.wrap(para, 85) or [""])]
        stream = "BT /F1 10 Tf 40 760 Td 13 TL " + " ".join(f"({_esc(ln)}) Tj T*" for ln in lines) + " ET"
        objs[page_ids[i]] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                             f"/Contents {page_ids[i] + 1} 0 R >>")
        objs[page_ids[i] + 1] = f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"
    info = 4 + 2 * n
    meta = []
    if title:
        meta.append(f"/Title ({_esc(title)})")
    if author:
        meta.append(f"/Author ({_esc(author)})")
    objs[info] = f"<< {' '.join(meta)} /CreationDate (D:20240115120000Z) >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for k in sorted(objs):
        offsets[k] = len(out)
        out += f"{k} 0 obj\n{objs[k]}\nendobj\n".encode("latin-1")
    xref = len(out)
    size = max(objs) + 1
    out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offsets[k]:010d} 00000 n \n" for k in range(1, size)).encode()
    out += f"trailer\n<< /Size {size} /Root 1 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _zip(files: dict[str, str | bytes], first: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if first:
            z.writestr(zipfile.ZipInfo(first), files[first], compress_type=zipfile.ZIP_STORED)
        for name, data in files.items():
            if name != first:
                z.writestr(name, data)
    return buf.getvalue()


CORE = ('<?xml version="1.0" encoding="UTF-8"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/'
        'metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{title}</dc:title><dc:creator>{author}</dc:creator>'
        '<dcterms:created xsi:type="dcterms:W3CDTF">2023-05-02T10:00:00Z</dcterms:created></cp:coreProperties>')


def make_docx(paragraphs: list[str], title="Field Notes", author="Grace Hopper", heading="Field Notes") -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = (f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>{heading}</w:t></w:r></w:p>' if heading else "")
    body += "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{p}</w:t></w:r></w:p>" for p in paragraphs)
    return _zip({
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                               '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                               '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                       '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                       '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/></Relationships>',
        "word/document.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>',
        "docProps/core.xml": CORE.format(title=title, author=author),
        "docProps/app.xml": '<?xml version="1.0" encoding="UTF-8"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Pages>3</Pages><Words>42</Words></Properties>',
    }, first="[Content_Types].xml")


def make_pptx(slides: list[tuple[str, str]]) -> bytes:
    from pptx import Presentation

    prs = Presentation()
    for title, body in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = body
    prs.core_properties.title = "Quarterly Review"
    prs.core_properties.author = "Katherine Johnson"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def make_xlsx(rows: list[list]) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    for r in rows:
        ws.append(r)
    wb.create_sheet("Notes").append(["Remember the reserve fund"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def make_epub(chapters: list[tuple[str, str]], title="The Little Book", author="Mary Shelley") -> bytes:
    items = "".join(f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(len(chapters)))
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    files = {
        "mimetype": "application/epub+zip",
        "META-INF/container.xml": '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                                  '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        "OEBPS/content.opf": f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
                             f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">x</dc:identifier>'
                             f'<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:date>1818-01-01</dc:date>'
                             f'<dc:language>en</dc:language></metadata><manifest>{items}</manifest><spine>{spine}</spine></package>',
    }
    for i, (h, body) in enumerate(chapters):
        files[f"OEBPS/c{i}.xhtml"] = (f'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{h}</title>'
                                      f'</head><body><h1>{h}</h1><p>{body}</p></body></html>')
    return _zip(files, first="mimetype")


def make_odf(kind: str, blocks: list[str], title="Open Notes") -> bytes:
    mt = {"odt": "application/vnd.oasis.opendocument.text", "odp": "application/vnd.oasis.opendocument.presentation"}[kind]
    ns = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
          'xmlns:dc="http://purl.org/dc/elements/1.1/"')
    if kind == "odt":
        body = f"<office:text><text:h>{title}</text:h>" + "".join(f"<text:p>{b}</text:p>" for b in blocks) + "</office:text>"
    else:
        body = "<office:presentation>" + "".join(
            f'<draw:page><draw:frame><draw:text-box><text:p>{b}</text:p></draw:text-box></draw:frame></draw:page>' for b in blocks) \
            + "</office:presentation>"
    return _zip({
        "mimetype": mt,
        "content.xml": f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ns}><office:body>{body}</office:body></office:document-content>',
        "meta.xml": f'<?xml version="1.0" encoding="UTF-8"?><office:document-meta {ns}><office:meta><dc:title>{title}</dc:title>'
                    f'<meta:initial-creator>Hedy Lamarr</meta:initial-creator><meta:creation-date>2022-02-02T09:00:00</meta:creation-date>'
                    f'<meta:document-statistic meta:page-count="2"/></office:meta></office:document-meta>',
    }, first="mimetype")


RTF = rb"{\rtf1\ansi{\fonttbl\f0\fswiss Helvetica;}\f0\pard Rich text works: the {\b bold} claim is that tea cools faster with milk added late.\par}"
