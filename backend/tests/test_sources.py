import pytest

from app.instagram import UnsupportedUrl
from app.sources import parse_source


@pytest.mark.parametrize("text,kind,key,url", [
    ("look https://www.instagram.com/reel/ABC_1/?igsh=x", "instagram", "ig:ABC_1", "https://www.instagram.com/reel/ABC_1/"),
    ("https://youtu.be/dQw4w9WgXcQ?si=abc", "youtube", "yt:dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "youtube", "yt:dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://youtube.com/shorts/abcDEF12345?feature=share", "youtube", "yt:abcDEF12345", "https://www.youtube.com/watch?v=abcDEF12345"),
    ("https://m.youtube.com/live/abcDEF12345", "youtube", "yt:abcDEF12345", "https://www.youtube.com/watch?v=abcDEF12345"),
    ("https://x.com/naval/status/1002103360646823936?s=46&t=zz", "x", "x:1002103360646823936", "https://x.com/naval/status/1002103360646823936"),
    ("https://twitter.com/naval/status/1002103360646823936", "x", "x:1002103360646823936", "https://x.com/naval/status/1002103360646823936"),
    ("https://www.reddit.com/r/AskHistorians/comments/abc123/why_did_rome_fall/?utm_source=share", "reddit", "reddit:abc123",
     "https://www.reddit.com/r/AskHistorians/comments/abc123/"),
    ("https://old.reddit.com/r/x/comments/abc123/", "reddit", "reddit:abc123", "https://www.reddit.com/r/x/comments/abc123/"),
    ("https://redd.it/abc123", "reddit", "reddit:abc123", "https://www.reddit.com/comments/abc123/"),
    ("https://www.reddit.com/r/AskHistorians/s/Zx9Yy", "reddit", "reddit-share:Zx9Yy", "https://www.reddit.com/r/AskHistorians/s/Zx9Yy"),
    ("https://bsky.app/profile/bsky.app/post/3l6oveex3ii2l", "bluesky", "bluesky:bsky.app/3l6oveex3ii2l",
     "https://bsky.app/profile/bsky.app/post/3l6oveex3ii2l"),
    ("look at this https://bsky.app/profile/Jay.BSKY.team/post/3l6oveex3ii2l/", "bluesky",
     "bluesky:jay.bsky.team/3l6oveex3ii2l", "https://bsky.app/profile/jay.bsky.team/post/3l6oveex3ii2l"),
    ("https://bsky.app/profile/did:plc:z72i7hdynmk6r22z27h6tvur/post/3l6oveex3ii2l?ref_src=embed", "bluesky",
     "bluesky:did:plc:z72i7hdynmk6r22z27h6tvur/3l6oveex3ii2l",
     "https://bsky.app/profile/did:plc:z72i7hdynmk6r22z27h6tvur/post/3l6oveex3ii2l"),
    ("https://www.bsky.app/profile/alice.example.com/post/3kabc2def3ghi#replies", "bluesky",
     "bluesky:alice.example.com/3kabc2def3ghi", "https://bsky.app/profile/alice.example.com/post/3kabc2def3ghi"),
    ("https://bsky.app/profile/bsky.app", "web", "web:bsky.app/profile/bsky.app", "https://bsky.app/profile/bsky.app"),
    ("https://news.ycombinator.com/item?id=38000000", "hn", "hn:38000000", "https://news.ycombinator.com/item?id=38000000"),
    ("Read this https://example.com/blog/post/?utm_source=x&ref=y#section", "web", "web:example.com/blog/post?ref=y",
     "https://example.com/blog/post?ref=y"),
    ("https://WWW.Example.com/a", "web", "web:example.com/a", "https://www.example.com/a"),
])
def test_parse(text, kind, key, url):
    p = parse_source(text)
    assert (p.kind, p.key, p.url) == (kind, key, url)


def test_instagram_profile_is_a_creator():
    p = parse_source("https://www.instagram.com/some.creator/")
    assert (p.kind, p.key) == ("creator", "creator:instagram:some.creator")


@pytest.mark.parametrize("text", ["", "just some words", "ftp://x.com/file"])
def test_no_link(text):
    with pytest.raises(UnsupportedUrl, match="link or an image"):
        parse_source(text)


def test_web_keeps_meaningful_short_params():
    a = parse_source("https://forum.example.org/viewtopic.php?t=123&utm_source=x")
    b = parse_source("https://forum.example.org/viewtopic.php?t=456")
    assert a.key != b.key and "t=123" in a.url and "utm_source" not in a.url
