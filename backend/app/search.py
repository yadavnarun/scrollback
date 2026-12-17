import re
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.pipeline.index import Embedder

RRF_K = 60
POOL = 50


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


@dataclass
class ReelHit:
    reel_id: int
    score: float
    snippet: str
    chunk_kind: str
    chunks: list[str]


def hybrid_search(session: Session, embedder: Embedder, query: str, limit: int = 20,
                  filters: Filters | None = None, reranker=None) -> list[ReelHit]:
    query = (query or "").strip()
    if not query:
        return []
    qvec = embedder.embed([query], kind="query")[0]
    where, fparams = (filters or Filters()).sql()
    vec_rows = session.execute(text("""
        SELECT c.id, c.reel_id, c.kind, c.text, c.embedding <=> CAST(:q AS vector) AS dist
        FROM chunks c JOIN reels r ON r.id = c.reel_id AND r.status = 'ready'
        WHERE c.embedding IS NOT NULL""" + where + """
        ORDER BY dist LIMIT :pool"""), {"q": str(qvec), "pool": POOL, **fparams}).all()
    vec_rows = [r for r in vec_rows if r.dist <= get_settings().search_max_distance]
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
            hit.snippet = body[:300]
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
    info = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_([h.reel_id for h in hits])))}
    solid = set(session.scalars(select(Reel.id).where(Reel.id.in_(list(info)), has_substance())))

    def about(h: ReelHit) -> str:  # what the item is about, not raw (possibly junk) chunks
        r = info.get(h.reel_id)
        head = f"{(r.title or r.source_title or '') if r else ''}. {(r.summary or '') if r else ''}"
        return f"{head} {h.snippet}"[:1500]

    scored = [(h, sc) for h, sc in zip(hits, reranker.score(query, [about(h) for h in hits])) if h.reel_id in solid]
    drop = {h.reel_id for h in hits if h.reel_id not in solid}
    if not scored:
        return drop
    best = max(sc for _, sc in scored)
    floor = max(cfg.rerank_min_score, best - cfg.rerank_relative_gap)
    if has_keyword_hits:
        floor = max(floor, cfg.rerank_keyword_floor)
    return drop | {h.reel_id for h, sc in scored if sc < floor}
    return ranked[:limit]
