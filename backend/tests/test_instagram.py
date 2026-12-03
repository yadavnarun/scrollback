import pytest

from app.instagram import UnsupportedUrl, parse_instagram_url


def test_reel_with_surrounding_text_and_tracking():
    p = parse_instagram_url("Check this https://www.instagram.com/reel/C9xYz_12/?igsh=abc")
    assert (p.kind, p.shortcode, p.url) == ("reel", "C9xYz_12", "https://www.instagram.com/reel/C9xYz_12/")


@pytest.mark.parametrize("url", [
    "https://www.instagram.com/reels/C9xYz_12/",
    "https://instagram.com/p/C9xYz_12",
    "https://www.instagram.com/tv/C9xYz_12/?utm_source=ig",
    "https://instagr.am/reel/C9xYz_12/",
    "https://m.instagram.com/reel/C9xYz_12/",
    "https://www.instagram.com/some.creator/reel/C9xYz_12/",
    "instagram.com/reel/C9xYz_12",
])
def test_reel_forms(url):
    p = parse_instagram_url(url)
    assert p.kind == "reel" and p.shortcode == "C9xYz_12"
    assert p.url == "https://www.instagram.com/reel/C9xYz_12/"


def test_profile():
    p = parse_instagram_url("https://www.instagram.com/some.creator/?hl=en")
    assert (p.kind, p.handle, p.shortcode) == ("profile", "some.creator", None)


@pytest.mark.parametrize("text", ["https://youtube.com/x", "hello", "", "https://www.instagram.com/explore/"])
def test_unsupported(text):
    with pytest.raises(UnsupportedUrl):
        parse_instagram_url(text)
