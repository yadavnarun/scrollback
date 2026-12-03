"""Keep tags a small, reusable vocabulary: one spelling per idea, reused across items."""
import re

from sqlalchemy import text
from sqlalchemy.orm import Session

MAX_TAGS = 6
MAX_ENTITIES = 6
GENERIC = {"tip", "tips", "video", "videos", "reel", "reels", "post", "article", "wikipedia", "history", "general",
           "misc", "other", "content", "information", "interesting", "fact", "facts", "learning", "education",
           "short-form video", "short form video", "short video", "reel content", "instagram", "comment cta",
           "call to action", "viral video", "social media content"}


def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip().lstrip("#").strip(" .,;:-_\"'"))


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tag_key(t: str) -> str:
    """Spelling-insensitive identity of a tag: case, punctuation, hyphens and simple plurals don't matter."""
    words = re.sub(r"[^\w+#]+", " ", _clean(t).lower()).split()
    return " ".join(_singular(w) for w in words)


def _style(t: str) -> str:
    # lowercase, but keep acronyms (ATS, API, SEO) as written
    return " ".join(w if (w.isupper() and len(w) >= 2) else w.lower() for w in t.split())


def normalize_tags(raw: list[str], vocabulary: list[str], limit: int = MAX_TAGS) -> list[str]:
    """Clean the model's tags, map each onto an existing spelling when it means the same, drop generic ones."""
    known = {}
    for v in vocabulary:
        known.setdefault(tag_key(v), v)
    out: list[str] = []
    seen: set[str] = set()
    for t in raw:
        t = _clean(t)
        k = tag_key(t)
        if not k or len(t) > 40 or k in seen or k in GENERIC or _singular(k) in GENERIC:
            continue
        seen.add(k)
        out.append(known.get(k) or _style(t))
        if len(out) >= limit:
            break
    return out


def looks_like_name(t: str) -> bool:
    """'Perpetual Planet', 'Daniel Kahneman' — tags are asked for in lowercase, so Title Case means a proper name."""
    words = [w for w in _clean(t).split() if w[:1].isalpha()]
    return len(words) >= 2 and all(w[0].isupper() and not w.isupper() for w in words)


def split_names(raw: list[str]) -> tuple[list[str], list[str]]:
    """Separate proper names the model slipped into tags from the concept tags."""
    names = [t for t in raw if looks_like_name(t)]
    return [t for t in raw if t not in names], names


def normalize_entities(raw: list[str], limit: int = MAX_ENTITIES) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for e in raw:
        e = _clean(e)
        if e and len(e) <= 60 and e.lower() not in seen:
            seen.add(e.lower())
            out.append(e)
    return out[:limit]


def tag_vocabulary(session: Session, limit: int = 200, exclude_reel_id: int | None = None) -> list[tuple[str, int]]:
    """Tags already in the library (optionally not counting one item's own), most used first."""
    rows = session.execute(text(
        "SELECT tag, count(*) AS n FROM reels, unnest(tags) AS tag WHERE id <> :ex "
        "GROUP BY tag ORDER BY n DESC, tag LIMIT :lim"), {"lim": limit, "ex": exclude_reel_id or -1}).all()
    return [(r.tag, r.n) for r in rows]
