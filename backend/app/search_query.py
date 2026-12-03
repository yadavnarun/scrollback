"""Hinglish (romanized Hindi) search queries: detect and translate to English before searching.

Multilingual embeddings and rerankers handle English and Devanagari well but romanized Hindi poorly
(measured on the owner's library), so such queries are translated once with the fast model and cached.
"""
import re
from collections import OrderedDict
from threading import Lock
from typing import Protocol


# Unambiguous romanized-Hindi words only (no English look-alikes such as log, tab, se, mai, kam, jab, kar, hum).
HINDI_WORDS = {
    "ka", "ki", "ke", "kya", "kyu", "kyun", "kyon", "kaise", "kaisa", "hai", "hain", "tha", "thi", "mein", "ko",
    "nahi", "nahin", "aur", "logon", "wala", "wali", "wale", "karna", "kare", "karo", "karte", "sabse", "zyada",
    "jyada", "bahut", "accha", "acha", "paise", "paisa", "nuksan", "kaun", "kab", "kahan", "kitna", "pehla", "pehle",
    "baare", "maine", "mujhe", "tum", "aap", "yeh", "woh", "liye", "darte", "khone", "shuruaat", "matlab", "samjhao",
    "batao", "chahiye", "sakte", "kaafi", "kuch", "sab", "bhi", "hota", "hoti", "lagta",
}
_LATIN = re.compile(r"^[A-Za-z0-9\s'?,.!-]+$")


def is_romanized_hindi(q: str) -> bool:
    words = re.findall(r"[a-z]+", q.lower())
    if not words or not _LATIN.match(q.strip()) or len(words) < 2:
        return False
    hits = sum(w in HINDI_WORDS for w in words)
    return hits >= 2 or (hits == 1 and len(words) <= 3 and words[-1] in {"hai", "hain", "kaise", "kya", "kyu"})


class Translator(Protocol):
    def translate(self, q: str) -> str: ...


class LLMTranslator:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["english"],
              "properties": {"english": {"type": "string"}}}

    def translate(self, q: str) -> str:
        from app.ai import structured

        data = structured(f"Translate this search query (romanized Hindi / Hinglish) into a short English search query. "
                          f"Keep names and technical terms.\n\n{q}", self.SCHEMA, task="fast",
                          system="You translate search queries. Output only the schema.", timeout=60)
        return data["english"].strip()


_cache: "OrderedDict[str, str]" = OrderedDict()
_lock = Lock()


def interpret_query(q: str, translator: Translator) -> str:
    q = q.strip()
    if not is_romanized_hindi(q):
        return q
    key = q.lower()
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    try:
        out = translator.translate(q) or q
    except Exception:  # noqa: BLE001 — search still works with the original text; don't retry on every keystroke
        out = q
    with _lock:
        _cache[key] = out
        while len(_cache) > 500:
            _cache.popitem(last=False)
    return out
