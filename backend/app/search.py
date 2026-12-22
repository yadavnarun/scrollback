import re
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.pipeline.index import Embedder

RRF_K = 60
POOL = 50
# Meaning-only hits the cross-encoder reads at a time, nearest first (see _weak_meaning_matches). Measured on a real
# library of 275 saves, 20 queries, against reading them all: 16 lost none of the 58 hits kept, 8 lost 2. Cutting each
# text short (400 characters) was faster still but changed what was found, so the texts stay whole.
GATE_BATCH = 16


@dataclass
class Filters:
    kinds: list[str] | None = None
    topic_ids: list[int] | None = None
    creator_id: int | None = None
    # Visibility (app.vaults): only items in these vaults; private note chunks only of this user / these vaults.
    # None = no restriction (internal callers only — every API path passes a scope).
    vault_ids: list[int] | None = None
    user_id: int | None = None
    member_vault_ids: list[int] | None = None  # every vault the user is in (vault-wide notes follow membership)

    @classmethod
    def for_scope(cls, scope, **kw) -> "Filters":
        return cls(vault_ids=list(scope.vault_ids), user_id=scope.user_id, member_vault_ids=list(scope.all_vault_ids),
                   **kw)

    def sql(self) -> tuple[str, dict]:
        parts, params = [], {}
        if self.vault_ids is not None:
            parts.append("EXISTS (SELECT 1 FROM vault_items vi_ WHERE vi_.reel_id = r.id AND vi_.vault_id = ANY(:vault_ids))")
            params["vault_ids"] = list(self.vault_ids) or [-1]
            parts.append("(c.user_id IS NULL OR c.user_id = :viewer_id)")
            params["viewer_id"] = self.user_id if self.user_id is not None else -1
            parts.append("(c.vault_id IS NULL OR c.vault_id = ANY(:member_vault_ids))")
            params["member_vault_ids"] = list(self.member_vault_ids or self.vault_ids) or [-1]
        if self.kinds:
            parts.append("r.kind = ANY(:kinds)"); params["kinds"] = list(self.kinds)
        if self.topic_ids:
            parts.append("EXISTS (SELECT 1 FROM reel_topics rt WHERE rt.reel_id = r.id AND rt.topic_id = ANY(:topic_ids))")
            params["topic_ids"] = list(self.topic_ids)
        if self.creator_id is not None:
            parts.append("r.creator_id = :creator_id"); params["creator_id"] = self.creator_id
        return ("".join(f" AND {p}" for p in parts), params)


SNIPPET_PREFERENCE = {"insight": 0, "summary": 1, "craft": 2, "note": 3, "screen": 4, "caption": 5, "transcript": 6, "body": 7}
_JUNK = re.compile(r"doi:|ISSN|ISBN|Retrieved|\barXiv\b|pp\. \d|\d{4}[–-]\d{4}", re.I)


def is_junk(s: str) -> bool:
    """Reference lists and citation dumps make useless snippets."""
    digits = sum(ch.isdigit() for ch in s)
    return bool(_JUNK.search(s)) or (len(s) > 0 and digits / len(s) > 0.15)


def excerpt(body: str, query: str, size: int = 300) -> str:
    """The part of a matching text to show: its start, or around the first searched word when that comes later."""
    words = [re.escape(w) for w in re.findall(r"\w+", query) if len(w) > 2]
    m = re.search(rf"\b(?:{'|'.join(words)})\b", body, re.I) if words else None
    if m is None or m.end() <= size:
        return body[:size]
    start = body.rfind(" ", 0, max(0, m.start() - 60)) + 1
    return ("..." if start else "") + body[start:start + size]


@dataclass
class ReelHit:
    reel_id: int
    score: float
    snippet: str
    chunk_kind: str
    chunks: list[str]


def _nearest(session: Session, embedder: Embedder, query: str, where: str, fparams: dict) -> list:
    """The chunks closest in meaning to the query, nearest first, within `search.max_distance`."""
    qvec = embedder.embed([query], kind="query")[0]
    rows = session.execute(text("""
        SELECT c.id, c.reel_id, c.kind, c.text, c.embedding <=> CAST(:q AS vector) AS dist
        FROM chunks c JOIN reels r ON r.id = c.reel_id AND r.status = 'ready'
        WHERE c.embedding IS NOT NULL""" + where + """
        ORDER BY dist LIMIT :pool"""), {"q": str(qvec), "pool": POOL, **fparams}).all()
    return [r for r in rows if r.dist <= get_settings().search_max_distance]


def hybrid_search(session: Session, embedder: Embedder, query: str, limit: int = 20,
                  filters: Filters | None = None, reranker=None, words_only: bool = False) -> list[ReelHit]:
    """`words_only`: just the items containing the words, without any model (milliseconds); the full search returns
    those too, plus matches by meaning."""
    query = (query or "").strip()
    if not query:
        return []
    where, fparams = (filters or Filters()).sql()
    vec_rows = [] if words_only else _nearest(session, embedder, query, where, fparams)
    fts_rows = session.execute(text("""
        SELECT c.id, c.reel_id, c.kind, c.text,
               ts_rank(c.tsv, websearch_to_tsquery('simple', :q)) AS rank
        FROM chunks c JOIN reels r ON r.id = c.reel_id AND r.status = 'ready'
        WHERE c.tsv @@ websearch_to_tsquery('simple', :q)""" + where + """
        ORDER BY rank DESC LIMIT :pool"""), {"q": query, "pool": POOL, **fparams}).all()

    scores: dict[int, float] = {}
    chunk_info: dict[int, tuple] = {}
    for ranked in (vec_rows, fts_rows):
        for rank, row in enumerate(ranked):
            scores[row.id] = scores.get(row.id, 0.0) + 1.0 / (RRF_K + rank + 1)
            chunk_info[row.id] = (row.reel_id, row.kind, row.text)

    by_reel: dict[int, ReelHit] = {}
    best: dict[int, tuple[float, int, str, str]] = {}  # reel -> (score, preference, kind, text) for the snippet
    for chunk_id, score in sorted(scores.items(), key=lambda kv: -kv[1]):
        reel_id, kind, body = chunk_info[chunk_id]
        hit = by_reel.get(reel_id)
        if hit is None:
            by_reel[reel_id] = hit = ReelHit(reel_id, score, "", kind, [body])
        else:
            hit.score += score * 0.1  # small boost for several matching chunks
            if len(hit.chunks) < 4:
                hit.chunks.append(body)
        if is_junk(body):
            continue
        cand = (score, SNIPPET_PREFERENCE.get(kind, 9), kind, body)
        cur = best.get(reel_id)
        # prefer a cleaner kind (insight/summary) when its score is close to the best match
        if cur is None or (cand[1] < cur[1] and cand[0] >= cur[0] * 0.8) or (cand[1] == cur[1] and cand[0] > cur[0]):
            best[reel_id] = cand
    for reel_id, hit in by_reel.items():
        if reel_id in best:
            _, _, hit.chunk_kind, body = best[reel_id]
            hit.snippet = excerpt(body, query)
    ranked = sorted(by_reel.values(), key=lambda h: -h.score)
    if reranker is not None and ranked:
        ranked = ranked[:max(limit * 2, 20)]  # gate a wider pool, then cut, so dropped hits are backfilled
        keyword_reels = {row.reel_id for row in fts_rows}
        meaning_only = [h for h in ranked if h.reel_id not in keyword_reels]
        if meaning_only:
            drop = _weak_meaning_matches(session, reranker, query, meaning_only, has_keyword_hits=bool(keyword_reels))
            ranked = [h for h in ranked if h.reel_id not in drop]
    return ranked[:limit]


def _weak_meaning_matches(session: Session, reranker, query: str, hits: list[ReelHit], has_keyword_hits: bool) -> set[int]:
    """Meaning-only hits (no keyword match) that aren't really about the query. Embeddings always return *something*
    nearest, so without this a unique or nonsense query never shows "no results". A meaning-only hit is kept only if
    - the item has substance (a non-trivia key point): near-empty items (a blank screenshot) have generic
      embeddings that sit close to every query;
    - the cross-encoder scores it at least `rerank_min_score`;
    - it is within `rerank_relative_gap` of the best meaning-only hit (one clear match beats a tail of weak ones);
    - when the query already matched some items by keyword, at least `rerank_keyword_floor` (only strong
      meaning matches join exact ones — "twttr" shouldn't also list unrelated items).
    Calibrated on bge-reranker-v2-m3 logits (relevant matches mostly score -6 .. +2; unrelated ones -7 .. -11); its
    int8 export (the default) scores on the same scale. scripts/eval_retrieval.py, 2026-12-17: at a -7 floor, queries
    near a save's theme but not about it ("slow cooker chili recipe" -> a vinaigrette) came back with results; -6 drops
    them without losing a labelled answer, and -4 starts losing real ones."""
    from app.digest import has_substance
    from app.models import Reel

    cfg = get_settings()
    solid = set(session.scalars(select(Reel.id).where(Reel.id.in_([h.reel_id for h in hits]), has_substance())))
    info = {r.id: r for r in session.execute(select(Reel.id, Reel.title, Reel.source_title, Reel.summary)
                                             .where(Reel.id.in_(solid)))}

    def about(h: ReelHit) -> str:  # what the item is about, not raw (possibly junk) chunks
        r = info[h.reel_id]
        return f"{r.title or r.source_title or ''}. {r.summary or ''} {h.snippet}"[:1500]

    def floor() -> float:
        f = max(cfg.rerank_min_score, max(sc for _, sc in scored) - cfg.rerank_relative_gap)
        return max(f, cfg.rerank_keyword_floor) if has_keyword_hits else f

    # The cross-encoder is nearly all of a search's time, and hits come nearest first: read them in batches and stop
    # at the first batch with nothing worth keeping, instead of reading 40 items to keep 3.
    todo, scored = [h for h in hits if h.reel_id in solid], []
    for i in range(0, len(todo), GATE_BATCH):
        batch = todo[i:i + GATE_BATCH]
        scored += zip(batch, reranker.score(query, [about(h) for h in batch]))
        if all(sc < floor() for _, sc in scored[i:]):
            break
    keep = {h.reel_id for h, sc in scored if sc >= floor()}
    return {h.reel_id for h in hits} - keep
