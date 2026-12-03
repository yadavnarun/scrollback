import pytest

from app.search_query import interpret_query, is_romanized_hindi


@pytest.mark.parametrize("q,yes", [
    ("paise khone ka dar", True), ("kyu log nuksan se zyada darte hain", True), ("video ki shuruaat kaise kare", True),
    ("pehla offer negotiation mein", True), ("fear of losing money", False), ("समुद्री कछुआ", False),
    ("first ever youtube video", False), ("dar", False),
])
def test_detects_romanized_hindi(q, yes):
    assert is_romanized_hindi(q) is yes


class FakeTranslator:
    def __init__(self): self.calls = 0
    def translate(self, q):
        self.calls += 1
        return "fear of losing money"


def test_interpret_translates_and_caches():
    t = FakeTranslator()
    assert interpret_query("paise khone ka dar", t) == "fear of losing money"
    assert interpret_query("paise khone ka dar", t) == "fear of losing money"
    assert t.calls == 1
    assert interpret_query("fear of losing money", t) == "fear of losing money" and t.calls == 1


def test_translator_failure_falls_back_to_original():
    class Broken:
        def translate(self, q): raise RuntimeError("cli down")
    assert interpret_query("kya hai yeh sab", Broken()) == "kya hai yeh sab"


def test_search_api_reports_interpretation(authed, db_session, monkeypatch):
    from app.api import search as search_api
    from tests.fakes import FakeEmbedder
    monkeypatch.setattr(search_api, "get_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(search_api, "get_reranker", lambda: None)
    monkeypatch.setattr(search_api, "get_translator", lambda: FakeTranslator())
    body = authed.get("/api/search", params={"q": "paise khone ka dar"}).json()
    assert body["interpreted_as"] == "fear of losing money"
