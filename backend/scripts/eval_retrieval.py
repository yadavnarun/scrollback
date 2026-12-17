"""Retrieval eval: how well do the local embedding + reranker models find the right saves?

Runs the app's real search path (`app.search.hybrid_search`: vector + keyword search fused with RRF, then the
cross-encoder gate on meaning-only matches, with the configured thresholds) over a labelled corpus
(scripts/eval_retrieval_data.py: the sample library plus near-neighbour distractors, ~1 in 8 in Hindi), indexed with
the app's own `index_step` and `FastEmbedder` / `CrossEncoderReranker`. For every embedder x reranker combination it
reports recall@5, recall@10 and MRR@10 over the labelled queries (Ask's retrieval: limit 10), how many "no answer"
queries correctly came back empty, and per-query model latency.

Models run one at a time and their outputs are cached (cache dir below), so with --prune-models only one model is ever
on disk: embedders are run first (corpus + queries embedded, then deleted), then each reranker over every embedder's
cached vectors. No AI provider is called.

It WIPES the database it is pointed at (drops the public schema for every run), so it refuses any database that has
items and wasn't made by a previous eval run. From backend/:

    docker compose -f ../docker-compose.dev.yml exec db createdb -U reel reel_eval
    MODEL_CACHE_DIR=/tmp/eval-models HF_HOME=/tmp/eval-models/hf uv run python scripts/eval_retrieval.py \\
        --database-url postgresql+psycopg://reel:reel@localhost:5433/reel_eval --prune-models \\
        --embedders intfloat/multilingual-e5-large,intfloat/multilingual-e5-large-int8,intfloat/multilingual-e5-small-int8 \\
        --rerankers BAAI/bge-reranker-v2-m3,BAAI/bge-reranker-v2-m3-int8,none
    docker compose -f ../docker-compose.dev.yml exec db dropdb -U reel reel_eval

Columns: recall@5 / recall@10 / MRR (of the first relevant item, within 10) for the whole search path; "dense" ones
rank items by their nearest chunk with the embedder alone (no keywords, no cutoff, no reranker), which separates the
embedder's own quality from the rest. --max-distances also tries other `search.max_distance` values: the default
(0.3) is calibrated for e5's narrow cosine range, so other model families need their own.

Results, 2026-12-17 (348 chunks, 69 queries, 6 no-answer; Apple M4 Pro CPU; latency = one query embedding / scoring
20 passages, the most a search gates), at the default thresholds:

    embedder + reranker                       GB    R@5   R@10  MRR   Hindi R@5  no-answer empty  dense MRR  ms
    e5-large + bge-reranker-v2-m3 (old)       4.51  94.1  94.1  97.1  86.1       6/6              99.3       13 / 1029
    e5-large-int8 + bge-reranker-v2-m3-int8   1.13  94.6  94.6  97.1  88.3       6/6              100.0      6 / 786
    e5-base-int8 + bge-reranker-v2-m3-int8    0.85  93.8  93.8  95.7  85.0       5/6              96.7       3 / 799
    e5-small-int8 + bge-reranker-v2-m3-int8   0.69  93.1  93.1  95.3  81.7       5/6              94.3       1 / 837
    e5-large-int8 + bge-reranker-base         1.60  92.5  92.5  97.8  72.2       5/6              100.0      6 / 282
    e5-large-int8 + ms-marco-MiniLM-L-12      0.68  84.5  84.5  94.2  52.2       5/6              100.0      6 / 136
    e5-large-int8, no reranker                0.56  98.4  99.3  87.6  92.8       0/6              100.0      6 / 0
    paraphrase-multilingual-MiniLM-L12 + v2-m3-int8, max_distance 1.0   0.79  93.8  93.8  96.4  85.0  4/6  94.4
    bge-m3 + v2-m3-int8, max_distance 1.0    2.84  92.6  92.6  95.7  79.4       4/6              95.0

2026-12-17, later: 2 paraphrase queries and 4 no-answer queries that share a word or theme with a save were added
(the paraphrases list a Hindi item among their answers, so they count towards the Hindi column too). With
e5-large-int8 + v2-m3-int8: search.rerank_min_score -7 → R@5 91.8, MRR 95.1, no-answer empty 8/10; -6 (now the
default) → 91.8, 95.8, 10/10; -5 → 91.8, 96.5, 10/10; -4 → 89.0, 93.7, 10/10 (real answers start to drop).
rerank_keyword_floor -3 … -7 made no difference on this corpus.

Without a reranker recall is higher but nothing is ever "no results" and MRR drops 10 points; the e5 int8 exports
match their full-precision originals (cosine 0.996 between their vectors, distances within 0.003 on average).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
from hashlib import sha1
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for `app`
os.environ.setdefault("REEL_WARMUP", "0")

MARKER = "_eval_retrieval"


# ------------------------------------------------------------------------------------------------ cached models

class CachedEmbedder:
    """The app's FastEmbedder, memoised on disk: the same text always gives the same vector, so later runs need no
    model at all. Times single-query calls that had to run the model."""

    def __init__(self, model: str, cache_dir: Path):
        from app.pipeline.index import FastEmbedder

        self.model, self.inner = model, FastEmbedder(model)
        self.path = cache_dir / f"emb-{_slug(model)}.json"
        self.memo: dict[str, list[float]] = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.query_ms: list[float] = []
        self.misses = 0

    def embed(self, texts, kind="passage"):
        keys = [f"{kind}\x00{t}" for t in texts]
        todo = [t for t, k in zip(texts, keys) if k not in self.memo]
        if todo:
            self.misses += len(todo)
            t0 = time.perf_counter()
            vecs = self.inner.embed(todo, kind=kind)
            if kind == "query" and len(todo) == 1:
                self.query_ms.append((time.perf_counter() - t0) * 1000)
            self.memo.update({f"{kind}\x00{t}": v for t, v in zip(todo, vecs)})
        return [self.memo[k] for k in keys]

    def save(self) -> None:
        self.path.write_text(json.dumps(self.memo))


class CachedReranker:
    """The app's CrossEncoderReranker, memoised per (query, text) for this run; times each call on the texts it scored."""

    def __init__(self, model: str):
        from app.pipeline.index import CrossEncoderReranker

        self.model, self.inner = model, CrossEncoderReranker(model)
        self.memo: dict[tuple[str, str], float] = {}
        self.calls: list[tuple[int, float]] = []  # (texts scored, ms)

    def score(self, query, texts):
        todo = [t for t in dict.fromkeys(texts) if (query, t) not in self.memo]
        if todo:
            t0 = time.perf_counter()
            scores = self.inner.score(query, todo)
            self.calls.append((len(todo), (time.perf_counter() - t0) * 1000))
            self.memo.update({(query, t): s for t, s in zip(todo, scores)})
        return [self.memo[(query, t)] for t in texts]


# Reference models fastembed doesn't list, beyond the e5 family the app registers itself (app.pipeline.index
# EXTRA_EMBEDDERS): name -> (repo, model file, extra files, dim, pooling, size GB).
REFERENCE = {
    "BAAI/bge-m3": ("BAAI/bge-m3", "onnx/model.onnx", ["onnx/model.onnx_data"], 1024, "CLS", 2.27),
}


def register_candidates() -> None:
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    from app.model_warmup import _fastembed_description
    from app.pipeline.index import register_extra_models

    register_extra_models()
    for name, (repo, file, extra, dim, pooling, size) in REFERENCE.items():
        if _fastembed_description("embed", name) is None:
            TextEmbedding.add_custom_model(name, pooling=getattr(PoolingType, pooling), normalization=True,
                                           sources=ModelSource(hf=repo), dim=dim, model_file=file,
                                           additional_files=extra, size_in_gb=size)


def _slug(model: str) -> str:
    return model.replace("/", "__") + "-" + sha1(model.encode()).hexdigest()[:6]


def model_info(kind: str, model: str) -> tuple[float | None, int | None, str | None]:
    """(download size in GB, dimensions, Hugging Face repo) from fastembed's model list."""
    from app.model_warmup import _fastembed_description

    found = _fastembed_description(kind, model)
    if not found:
        return None, None, None
    _, d = found
    return d.size_in_GB, getattr(d, "dim", None), d.sources.hf


def prune(kind: str, model: str) -> None:
    """Delete the model's files from the cache and drop it from memory."""
    from app.config import get_settings
    from app.model_warmup import hf_repo_dir
    from app.pipeline.index import CrossEncoderReranker, FastEmbedder

    (FastEmbedder if kind == "embed" else CrossEncoderReranker)._models.pop(model, None)
    _, _, repo = model_info(kind, model)
    cache = Path(get_settings().model_cache_dir).resolve()
    if repo:
        shutil.rmtree(hf_repo_dir(cache, repo), ignore_errors=True)
    # newer huggingface_hub keeps file contents in one shared cache/blobs folder: drop what no snapshot links to
    shared = cache / "blobs"
    if shared.is_dir():
        used = {p.resolve() for snap in cache.glob("models--*/snapshots") for p in snap.rglob("*") if p.is_symlink()}
        for f in shared.rglob("*"):
            if f.is_file() and not f.name.startswith(".") and f.resolve() not in used:
                f.unlink()


# ------------------------------------------------------------------------------------------------ database

def reset_database(url: str, dim: int):
    """Fresh schema at migration head, with the embedding column sized for this embedder."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    eng = create_engine(url)
    with eng.begin() as c:
        tables = set(inspect(c).get_table_names())
        if "reels" in tables and MARKER not in tables and c.execute(text("SELECT count(*) FROM reels")).scalar():
            sys.exit(f"Refusing to wipe {url.rsplit('@', 1)[-1]}: it has items and wasn't made by this eval.")
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    here = Path(__file__).resolve().parents[1]
    cfg = Config(str(here / "alembic.ini"))
    cfg.set_main_option("script_location", str(here / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    os.environ["DATABASE_URL"] = url
    from app.config import get_settings

    get_settings.cache_clear()
    command.upgrade(cfg, "head")
    from sqlalchemy.orm import Session

    from app.search_models import _resize, _use_dim, column_dim

    with Session(eng) as s:  # sized as app.search_models does when an install switches models
        s.execute(text(f"CREATE TABLE {MARKER} (id int)"))
        if column_dim(s) != dim:
            _resize(s, dim)
        s.commit()
    _use_dim(dim)
    return eng


def seed(session, embedder, data_dir: Path) -> int:
    """The sample library (the app's own seeding) plus the extra eval items, indexed with `index_step`."""
    from sqlalchemy import func, select

    from app.models import Chunk, Insight, Reel, VaultItem
    from app.pipeline.index import index_step
    from app.sample import seed_demo_database
    from app.vaults import personal_vault_id
    from scripts.eval_retrieval_data import EXTRA

    owner = seed_demo_database(session, embedder, data_dir)
    vid = personal_vault_id(session, owner)
    for i, (title, kind, lang, summary, tags, points, transcript) in enumerate(EXTRA):
        r = Reel(kind=kind, source_key=f"eval:{i}", url=f"https://example.com/eval/{i}", title=title, summary=summary,
                 tags=tags, status="ready", transcript_original=transcript, transcript_lang=lang.split("-")[0],
                 features={})
        r.vault_items.append(VaultItem(vault_id=vid, added_by=owner))
        r.insights = [Insight(position=p, text=t, importance="core" if p == 0 else "supporting", kind="tactic")
                      for p, t in enumerate(points)]
        session.add(r)
        session.flush()
        index_step(session, r, embedder)
    session.flush()
    return session.scalar(select(func.count()).select_from(Chunk))


# ------------------------------------------------------------------------------------------------ metrics

def evaluate(session, embedder, reranker) -> dict:
    from sqlalchemy import select, text

    from app.models import Reel
    from app.search import hybrid_search
    from scripts.eval_retrieval_data import NO_ANSWER, QUERIES

    title_of = dict(session.execute(select(Reel.id, Reel.title)).all())
    rows = []
    for q, relevant in QUERIES:
        missing = [t for t in relevant if t not in title_of.values()]
        assert not missing, f"unknown titles in labels: {missing}"
        hits = [title_of[h.reel_id] for h in hybrid_search(session, embedder, q, limit=10, reranker=reranker)]
        rel = set(relevant)
        first = next((i for i, t in enumerate(hits) if t in rel), None)
        # the embedder alone: items ranked by their nearest chunk (no keywords, no distance cutoff, no reranker)
        qv = str(embedder.embed([q], kind="query")[0])
        dense = [title_of[rid] for rid, in session.execute(text(
            "SELECT reel_id FROM chunks WHERE embedding IS NOT NULL GROUP BY reel_id "
            "ORDER BY min(embedding <=> CAST(:q AS vector)) LIMIT 10"), {"q": qv})]
        dfirst = next((i for i, t in enumerate(dense) if t in rel), None)
        rows.append({"q": q, "r5": len(rel & set(hits[:5])) / len(rel), "r10": len(rel & set(hits[:10])) / len(rel),
                     "rr": 0.0 if first is None else 1.0 / (first + 1), "hit1": hits[:1],
                     "d5": len(rel & set(dense[:5])) / len(rel), "drr": 0.0 if dfirst is None else 1.0 / (dfirst + 1),
                     "hindi": any("ऀ" <= ch <= "ॿ" for ch in q + "".join(relevant))})
    leaks = {q: [title_of[h.reel_id] for h in hybrid_search(session, embedder, q, limit=10, reranker=reranker)]
             for q in NO_ANSWER}
    empty = [len(found) for found in leaks.values()]

    def avg(key, sel=lambda r: True):
        xs = [r[key] for r in rows if sel(r)]
        return 100 * sum(xs) / len(xs) if xs else float("nan")
    return {"recall@5": avg("r5"), "recall@10": avg("r10"), "mrr": avg("rr"),
            "hindi_recall@5": avg("r5", lambda r: r["hindi"]), "hindi_mrr": avg("rr", lambda r: r["hindi"]),
            "dense_recall@5": avg("d5"), "dense_mrr": avg("drr"),
            "no_answer_empty": f"{sum(n == 0 for n in empty)}/{len(empty)}",
            "no_answer_hits": sum(empty) / len(empty), "queries": len(rows),
            "misses": [r["q"] for r in rows if r["rr"] == 0],
            "no_answer_leaks": {q: found[:3] for q, found in leaks.items() if found}}


# ------------------------------------------------------------------------------------------------ main

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", required=True, help="a throwaway database: it is wiped for every run")
    ap.add_argument("--embedders", default="intfloat/multilingual-e5-large,intfloat/multilingual-e5-large-int8")
    ap.add_argument("--rerankers", default="BAAI/bge-reranker-v2-m3,BAAI/bge-reranker-v2-m3-int8,none",
                    help="'none' = no reranker gate")
    ap.add_argument("--cache-dir", default=None, help="model output cache (default: a folder in the system temp dir)")
    ap.add_argument("--prune-models", action="store_true", help="delete each model's files once it has run")
    ap.add_argument("--max-distances", default="config",
                    help="search.max_distance values to try, comma-separated ('config' = the configured one); the "
                         "default 0.3 is calibrated for e5's cosine distances, other model families need their own")
    ap.add_argument("--json", default=None, help="also write the results here")
    a = ap.parse_args()

    from sqlalchemy.orm import Session

    register_candidates()
    from app.config import get_settings

    configured = get_settings().search.max_distance
    max_distances = [None if x == "config" else float(x) for x in a.max_distances.split(",")]
    cache = Path(a.cache_dir or Path(tempfile.gettempdir()) / "scrollback-eval-cache")
    cache.mkdir(parents=True, exist_ok=True)
    embedders = [m for m in a.embedders.split(",") if m]
    rerankers = [m for m in a.rerankers.split(",") if m]
    from scripts.eval_retrieval_data import NO_ANSWER, QUERIES

    # 1. embed the corpus and the queries with each embedder (one model on disk at a time)
    emb_stats: dict[str, dict] = {}
    for m in embedders:
        size, dim, _ = model_info("embed", m)
        if dim is None:
            sys.exit(f"{m}: not a fastembed model (see app.pipeline.index for the extra ones Scrollback registers)")
        emb = CachedEmbedder(m, cache)
        eng = reset_database(a.database_url, dim)
        with tempfile.TemporaryDirectory() as d, Session(eng) as s:
            t0 = time.perf_counter()
            chunks = seed(s, emb, Path(d))
            index_s = time.perf_counter() - t0
            emb.inner.embed(["warm up"], kind="query")
            for q in [q for q, _ in QUERIES] + NO_ANSWER:
                emb.embed([q], kind="query")
            s.rollback()
        eng.dispose()
        emb.save()
        stats_file = cache / f"stats-{_slug(m)}.json"  # timings from the run that actually ran the model
        old = json.loads(stats_file.read_text()) if stats_file.exists() else {}
        emb_stats[m] = {"size_gb": size, "dim": dim, "chunks": chunks,
                        "index_s": index_s if emb.misses else old.get("index_s"),
                        "query_ms": statistics.median(emb.query_ms) if emb.query_ms else old.get("query_ms")}
        stats_file.write_text(json.dumps(emb_stats[m]))
        print(f"embedded with {m}: {chunks} chunks, {emb.misses} new texts", flush=True)
        if a.prune_models:
            prune("embed", m)

    # 2. each reranker over every embedder's cached vectors
    results = []
    for rm in rerankers:
        rr = None if rm == "none" else CachedReranker(rm)
        for m in embedders:
            emb = CachedEmbedder(m, cache)
            eng = reset_database(a.database_url, emb_stats[m]["dim"])
            with tempfile.TemporaryDirectory() as d, Session(eng) as s:
                seed(s, emb, Path(d))
                s.flush()
                if rr is not None and not rr.calls:
                    rr.inner.score("warm up", ["warm up"])
                runs = []
                for dist in max_distances:
                    get_settings().search.max_distance = dist if dist is not None else configured
                    runs.append((dist, evaluate(s, emb, rr)))
                get_settings().search.max_distance = configured
                s.rollback()
            eng.dispose()
            assert emb.misses == 0, f"{m}: texts not in the embedding cache ({emb.misses})"
            rsize = model_info("rerank", rm)[0] if rr else 0.0
            per_pair = (sum(ms for _, ms in rr.calls) / sum(n for n, _ in rr.calls)) if rr and rr.calls else 0.0
            for dist, res in runs:
                row = {"embedder": m, "reranker": rm, "max_distance": configured if dist is None else dist,
                       "size_gb": round((emb_stats[m]["size_gb"] or 0) + (rsize or 0), 2),
                       "embed_query_ms": emb_stats[m]["query_ms"], "rerank_ms_per_pair": per_pair, **res}
                results.append(row)
                print(f"{m} + {rm} @ {row['max_distance']}: R@5 {res['recall@5']:.1f}  R@10 {res['recall@10']:.1f}  "
                      f"MRR {res['mrr']:.1f}  hindi R@5 {res['hindi_recall@5']:.1f}  "
                      f"no-answer empty {res['no_answer_empty']}  misses {res['misses']}  no-answer leaks {res['no_answer_leaks']}", flush=True)
        if a.prune_models and rr is not None:
            prune("rerank", rm)

    print("\n| embedder | reranker | max distance | download GB | recall@5 | recall@10 | MRR | Hindi R@5 "
          "| no-answer empty | dense R@5 | dense MRR | query embed ms | rerank ms (20 pairs) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in results:
        print(f"| {r['embedder']} | {r['reranker']} | {r['max_distance']} | {r['size_gb']:.2f} | {r['recall@5']:.1f} | {r['recall@10']:.1f} | "
              f"{r['mrr']:.1f} | {r['hindi_recall@5']:.1f} | {r['no_answer_empty']} | {r['dense_recall@5']:.1f} | {r['dense_mrr']:.1f} | {r['embed_query_ms'] or 0:.0f} | "
              f"{20 * r['rerank_ms_per_pair']:.0f} |")
    print(f"\n{len(QUERIES)} labelled queries, {len(NO_ANSWER)} no-answer queries; "
          f"corpus {next(iter(emb_stats.values()))['chunks']} chunks.")
    if a.json:
        Path(a.json).write_text(json.dumps({"embedders": emb_stats, "results": results}, indent=1))


if __name__ == "__main__":
    main()
