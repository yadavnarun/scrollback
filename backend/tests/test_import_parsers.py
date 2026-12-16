"""Bulk import parsers: one fixture per export format (tests/fixtures/imports), plus the untrusted-input limits."""
import io
import zipfile
from pathlib import Path

import pytest

from app import import_parsers as ip
from app.import_parsers import ImportFormatError, parse_bytes, parse_text, playlist_id

FIX = Path(__file__).parent / "fixtures" / "imports"


def parse(name: str):
    return parse_bytes((FIX / name).read_bytes(), name)


def test_browser_bookmarks_keep_only_http_links():
    f = parse("bookmarks.html")
    assert f.source == "bookmarks"
    assert f.links == ["https://paulgraham.com/greatwork.html", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
                       "https://example.com/essay?utm_source=x", "http://localhost:3000/admin", "http://192.168.1.1/",
                       "https://www.instagram.com/reel/Cabc123XYZ/?igsh=abc", "https://example.com/essay"]
    # javascript: bookmarklets and Firefox place: queries are gone; private hosts are dropped later (sort_links)


def test_pocket_html_and_csv():
    html = parse("pocket.html")
    assert html.source == "pocket" and len(html.links) == 3 and html.links[1] == "https://news.ycombinator.com/item?id=39000000"
    csv = parse("pocket.csv")
    assert csv.source == "pocket"
    assert csv.links == ["https://www.theatlantic.com/technology/archive/2024/01/long-read/677000/", "https://example.org/a-post"]


def test_raindrop_reads_the_url_column_not_cover_images():
    f = parse("raindrop.csv")
    assert f.source == "raindrop"
    assert f.links == ["https://example.net/design-systems",
                       "https://www.reddit.com/r/programming/comments/abc123/some_title/"]


def test_readwise_reader_csv():
    f = parse("readwise_reader.csv")
    assert f.source == "readwise" and f.links == ["https://example.com/reader-essay", "https://youtu.be/9bZkp7q19f0"]


def test_generic_csv_finds_its_header_and_ignores_links_in_other_columns():
    f = parse("generic.csv")
    assert f.source == "csv" and f.links == ["https://example.com/one", "https://example.com/two"]


def test_instagram_saved_posts_json_and_collections():
    assert parse("saved_posts.json").links == ["https://www.instagram.com/reel/C1a2b3c4d5E/",
                                               "https://www.instagram.com/p/C9z8y7x6w5V/"]
    assert parse("saved_posts.json").source == "instagram"
    col = parse("saved_collections.json")
    assert col.source == "instagram"
    assert col.links == ["https://www.instagram.com/reel/C1a2b3c4d5E/", "https://www.instagram.com/p/DAbCdEfGhIj/"]


def test_instagram_newer_label_values_json():
    f = parse("saved_posts_label_values.json")
    assert f.source == "instagram"
    assert "https://www.instagram.com/reel/DEf1Gh2Ij3K/" in f.links
    assert "https://www.instagram.com/some.creator" in f.links  # the owner's profile: dropped later as a "profile"


def test_instagram_saved_posts_html():
    f = parse("saved_posts.html")
    assert f.source == "instagram"
    assert f.links == ["https://www.instagram.com/reel/C1a2b3c4d5E/", "https://www.instagram.com/p/Cqw3er4ty5U/"]


def test_google_takeout_playlist_csv_new_and_old_layouts():
    new = parse("takeout_watch_later.csv")
    assert new.source == "takeout"
    assert new.links == ["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/watch?v=9bZkp7q19f0"]
    old = parse("takeout_old.csv")  # a playlist header block, a blank line, then the real header
    assert old.source == "takeout" and old.links == ["https://www.youtube.com/watch?v=kJQP7kiw5Fk"]


def test_pasted_text_trims_punctuation_and_skips_other_schemes():
    f = parse("pasted.txt")
    assert f.source == "text"
    assert f.links == ["https://www.instagram.com/reel/C1a2b3c4d5E/?igsh=xyz", "https://youtu.be/dQw4w9WgXcQ",
                       "https://example.com/one", "https://example.com/two", "https://www.instagram.com/some.creator/"]


def test_markdown_paste_that_starts_with_a_bracket_is_still_text():
    assert parse_text("[a](https://example.com/a) and [b](https://example.com/b)").links == [
        "https://example.com/a", "https://example.com/b"]


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_instagram_export_zip_reads_only_the_saved_files():
    data = _zip({
        "your_instagram_activity/saved/saved_posts.json": (FIX / "saved_posts.json").read_bytes(),
        "your_instagram_activity/messages/inbox/friend_1/message_1.json":
            b'{"messages": [{"share": {"link": "https://example.com/from-a-dm"}}]}',
        "media/posts/202401/photo.jpg": b"\xff\xd8\xff",
    })
    f = parse_bytes(data, "instagram-export.zip")
    assert f.source == "instagram" and "https://example.com/from-a-dm" not in f.links
    assert f.links == ["https://www.instagram.com/reel/C1a2b3c4d5E/", "https://www.instagram.com/p/C9z8y7x6w5V/"]


def test_takeout_and_pocket_zips():
    t = parse_bytes(_zip({"Takeout/YouTube and YouTube Music/playlists/Watch later-videos.csv":
                          (FIX / "takeout_watch_later.csv").read_bytes(),
                          "Takeout/YouTube and YouTube Music/history/watch-history.html": b"<a href='https://x.com/a/status/1'>"}),
                    "takeout.zip")
    assert t.source == "takeout" and len(t.links) == 2
    p = parse_bytes(_zip({"part_000000.csv": (FIX / "pocket.csv").read_bytes()}), "pocket.zip")
    assert p.source == "pocket" and len(p.links) == 2


def test_zip_without_anything_we_know_is_refused():
    with pytest.raises(ImportFormatError, match="saved_posts.json"):
        parse_bytes(_zip({"a.jpg": b"x", "b.png": b"y"}), "x.zip")


def test_zip_bomb_member_is_refused(monkeypatch):
    monkeypatch.setattr(ip, "MAX_MEMBER_BYTES", 10_000)
    data = _zip({"saved/saved_posts.json": b"{" + b" " * 200_000 + b"}"})  # tiny compressed, big expanded
    assert len(data) < 5_000
    with pytest.raises(ImportFormatError, match="too big"):
        parse_bytes(data, "bomb.zip")


def test_zip_member_is_cut_off_at_the_cap_whatever_its_header_says(monkeypatch):
    monkeypatch.setattr(ip, "MAX_MEMBER_BYTES", 1000)
    z = zipfile.ZipFile(io.BytesIO(_zip({"saved_posts.json": b"[" + b" " * 50_000 + b"]"})))
    info = z.infolist()[0]
    info.file_size = 10  # a lying header: never more than the cap is read, and the mismatch is refused cleanly
    with pytest.raises(ImportFormatError, match="damaged"):
        ip._read_member(z, info, 10**9)


def test_zip_inside_zip_is_not_opened():
    with pytest.raises(ImportFormatError, match="zip inside a zip"):
        parse_bytes(_zip({"saved_posts.json": _zip({"x.json": b"[]"})}), "outer.zip")


def test_deeply_nested_json_is_refused_not_crashed():
    with pytest.raises(ImportFormatError):
        parse_bytes(b"[" * 200_000 + b"]" * 200_000, "deep.json")


def test_link_cap(monkeypatch):
    monkeypatch.setattr(ip, "MAX_LINKS", 3)
    f = parse_text("\n".join(f"https://example.com/{i}" for i in range(10)))
    assert len(f.links) == 3 and f.truncated


def test_latin1_and_bom_files_decode():
    assert parse_bytes("café https://example.com/é".encode("latin-1"), "notes.txt").links == ["https://example.com/\xe9"]
    assert parse_bytes(b"\xef\xbb\xbfurl\nhttps://example.com/a\n", "a.csv").links == ["https://example.com/a"]


def test_playlist_links():
    assert playlist_id("https://www.youtube.com/playlist?list=PLabc_123") == "PLabc_123"
    assert playlist_id("https://youtube.com/playlist?si=x&list=WL") == "WL"
    assert playlist_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabc") is None  # one video, as shared
