"""Tag tidy-up: merge near-duplicate tags ("ai agent" / "ai agents", "diy project" / "diy projects") into one spelling.

Embeddings propose candidates (each tag's closest other tags); the fast model confirms which really name the same
idea (never broader/narrower pairs). Merges are applied to every save and kept in `tag_aliases`, so new saves use
the canonical spelling too (`apply_aliases`, called from the understand step)."""
import logging
from typing import Protocol

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Reel, TagAlias
from app.tagging import tag_key

log = logging.getLogger("reel.tags")
CANDIDATE_SIM = 0.9   # e5 cosine: unrelated short phrases sit around 0.8, near-duplicates above ~0.9
MAX_GROUPS = 60


class Merger(Protocol):
    def merges(self, groups: list[list[dict]]) -> list[dict]: ...


class LLMMerger:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["merges"], "properties": {"merges": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["canonical", "aliases"],
                                   "properties": {"canonical": {"type": "string"},
                                                  "aliases": {"type": "array", "items": {"type": "string"}}}}}}}

    def merges(self, groups):
        from app.ai import structured
        from app.prompts import render

        data = structured(render("tag_merge", groups=groups), self.SCHEMA, task="fast",
                          system=render("tag_merge_system"), timeout=180)
        return data.get("merges") or []


def tag_counts(session: Session) -> dict[str, int]:
    return {r.tag: r.n for r in session.execute(text(
        "SELECT tag, count(*) AS n FROM reels, unnest(tags) AS tag GROUP BY tag"))}


def candidate_groups(counts: dict[str, int], embedder) -> list[list[dict]]:
    """Connected groups of tags whose embeddings are very close (or whose spelling key matches)."""
    tags = sorted(counts)
    if len(tags) < 2:
        return []
    parent = {t: t for t in tags}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    by_key: dict[str, str] = {}
    for t in tags:
        k = tag_key(t)
        if k in by_key:
            union(t, by_key[k])
        by_key.setdefault(k, t)
    vecs = np.array(embedder.embed(tags, kind="query"), dtype=float)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    sims = vecs @ vecs.T
    np.fill_diagonal(sims, 0)
    for i, t in enumerate(tags):
        for j in np.argsort(-sims[i])[:3]:
            if sims[i, j] >= CANDIDATE_SIM:
                union(t, tags[j])
    groups: dict[str, list[str]] = {}
    for t in tags:
        groups.setdefault(find(t), []).append(t)
    out = [sorted(({"tag": t, "n": counts[t]} for t in g), key=lambda x: -x["n"]) for g in groups.values() if 1 < len(g) <= 8]
    out.sort(key=lambda g: -sum(x["n"] for x in g))
    return out[:MAX_GROUPS]


def apply_aliases(session: Session, tags: list[str]) -> list[str]:
    """Map tags through the merges made so far (keeps order, drops duplicates)."""
    if not tags:
        return tags
    alias = dict(session.execute(select(TagAlias.alias, TagAlias.canonical).where(TagAlias.alias.in_(tags))).all())
    out: list[str] = []
    for t in tags:
        c = alias.get(t, t)
        if c not in out:
            out.append(c)
    return out


def tidy_tags(session: Session, embedder, merger: Merger) -> int:
    """Find and apply tag merges. Returns how many tags were merged away."""
    counts = tag_counts(session)
    groups = candidate_groups(counts, embedder)
    if not groups:
        return 0
    allowed = {x["tag"] for g in groups for x in g}
    mapping: dict[str, str] = {}
    for m in merger.merges(groups):
        canon = (m.get("canonical") or "").strip()
        if canon not in allowed:
            continue
        for a in m.get("aliases") or []:
            a = a.strip()
            if a in allowed and a != canon and a not in mapping and canon not in mapping:
                mapping[a] = canon
    if not mapping:
        return 0
    for a, c in mapping.items():
        session.merge(TagAlias(alias=a[:100], canonical=c[:100]))
        # earlier merges that pointed at a tag now merged away follow it
        for old in session.scalars(select(TagAlias).where(TagAlias.canonical == a)):
            old.canonical = c
    for r in session.scalars(select(Reel).where(Reel.tags.overlap(list(mapping)))):
        r.tags = apply_aliases(session, list(r.tags))
    session.flush()
    log.info("merged %d tags", len(mapping))
    return len(mapping)
