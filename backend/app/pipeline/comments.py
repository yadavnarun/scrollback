"""What people say under a post: kept with the save (features.comments) so the notes can say how people reacted, what
draws them in and what the creator answered about how it was made.

Only the words, the like count and whether the creator wrote it are kept — never who the commenters are.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

MAX_CHARS = 400  # per comment
_WORDS = re.compile(r"[^\W\d_]{2,}")


def clean(items: Iterable[dict], limit: int) -> list[dict]:
    """[{text, likes, creator}] → the ones worth reading: no emoji-only or tag-a-friend comments, no repeats; the
    creator's own first, then the most liked (the site's order breaks ties)."""
    out, seen = [], set()
    for c in items:
        text = re.sub(r"\s+", " ", str(c.get("text") or "")).strip()
        key = re.sub(r"\W+", "", text.lower())
        if not _WORDS.search(re.sub(r"@[\w.]+", "", text)) or key in seen:
            continue
        seen.add(key)
        row = {"text": text if len(text) <= MAX_CHARS else text[:MAX_CHARS].rstrip() + "…", "likes": int(c.get("likes") or 0)}
        if c.get("creator"):
            row["creator"] = True
        out.append(row)
    out.sort(key=lambda r: (not r.get("creator"), -r["likes"]))
    return out[:limit]


def from_ytdlp(info: dict, limit: int) -> list[dict]:
    """A yt-dlp info dict's comments (YouTube and Instagram have them)."""
    from app.pipeline.fetch import pick_handle

    creator = (pick_handle(info) or "").lower()
    return clean(({"text": c.get("text"), "likes": c.get("like_count"),
                   "creator": c.get("author_is_uploader") or (creator and str(c.get("author") or "").lstrip("@").lower() == creator)}
                  for c in info.get("comments") or []), limit)


def comment_lines(features: dict | None) -> list[str]:
    """The kept comments as prompt lines."""
    out = []
    for c in (features or {}).get("comments") or []:
        who = "[the creator] " if c.get("creator") else f"[{c['likes']} likes] " if c.get("likes") else ""
        out.append(f"- {who}{c.get('text', '')}")
    return out
