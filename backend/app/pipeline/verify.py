"""Verify: a cheap second model checks the notes `understand` wrote against the item's own sources.

Policy (never fails the item — any error is logged and the step is skipped):
  * the checker sees the item's own sources plus where it came from (<item>: type, site, URL, creator, date), so
    the writer's legitimate use of that context isn't flagged as unsupported;
  * cheap fixes are applied directly: insights judged unsupported ("no") are dropped — never all of them, and never
    one whose recall card has review history or practice log; vague ones and near-duplicates are trimmed; tags and
    topics the checker names as wrong (bad_tags / bad_topics) are removed;
  * a point that is only partly right is corrected in place: the checker returns the corrected wording with its
    verdict (no extra AI call), and so for a wrong title or summary. Corrections may take claims out or soften them,
    not reword the facts: the checker is a small model and is sometimes wrong itself (`safe_fix`). Claims the checker thinks come from the
    images, which it can't see, are left alone;
  * only when that can't fix it — the score is < RETRY_BELOW (misleading notes) or more than RETRY_BAD_FRAC of the
    insights are unsupported — `understand` is re-run ONCE (capped at RETRY_TIMEOUT_S) with the critique as reviewer
    feedback (through understand_step, so review cards carry over), the new draft is checked again and whichever
    version scores higher is kept (the retry runs in a savepoint, so keeping the first draft is an exact rollback);
  * the result is stored as features.quality = {score, issues, retried, checked_at, dropped, corrected}; issues the
    kept draft no longer has (dropped or corrected insights, removed tags) aren't listed.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Protocol

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.models import Insight, Practice, Reel, ReviewCard
from app.pipeline.comments import comment_lines
from app.pipeline.understand import CARD_FIELDS
from app.storage import Storage

log = logging.getLogger("reel.verify")

RETRY_BELOW = 55        # 70 = "minor problems" (fixed in place); below ~50 = misleading or mostly filler
RETRY_BAD_FRAC = 0.3    # share of insights the checker calls unsupported ("no") that is worth a re-write
RETRY_TIMEOUT_S = 150   # the re-write is a bonus: give up on it rather than hold the item for minutes
MIN_SOURCE_CHARS = 40
# Generous on purpose: a checker that sees less than the writer did calls true points invented.
SOURCE_LIMITS = {"transcript": 60000, "transcript_en": 40000, "screen_text": 6000, "caption": 5000,
                 "body_text": 60000, "how_its_made": 2000, "note": 1000, "comments": 12000, "parts": 30000}


class InsightCheck(BaseModel):
    index: int
    supported: str  # yes | partly | no | visual (probably from the images, which the checker can't see)
    specific: str   # yes | no
    issue: str
    fixed_text: str = ""      # "partly" only: the point (and its question / answer) with the wrong part corrected
    fixed_question: str = ""
    fixed_answer: str = ""


class QualityCheck(BaseModel):
    insights: list[InsightCheck]
    title_ok: bool
    summary_ok: bool
    tags_ok: bool
    bad_tags: list[str] = []
    bad_topics: list[str] = []
    score: int
    critique: str
    fixed_title: str = ""
    fixed_summary: str = ""


def check_schema() -> dict:
    from app.pipeline.understand import _close

    raw = QualityCheck.model_json_schema()
    schema = _close(raw, raw.get("$defs", {}))
    item = schema["properties"]["insights"]["items"]["properties"]
    item["supported"]["enum"] = ["yes", "partly", "no", "visual"]
    item["specific"]["enum"] = ["yes", "no"]
    schema["properties"]["score"].update(minimum=0, maximum=100)
    return schema


# Prompts: app/prompts/verify*.j2 (overridable with prompts.dir).


def _cut(text: str | None, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + " …[truncated]"


SITE = {"instagram": "Instagram", "youtube": "YouTube", "x": "X (Twitter)", "reddit": "Reddit", "hn": "Hacker News",
        "bluesky": "Bluesky", "tiktok": "TikTok", "web": "a website", "image": "a screenshot/image the owner uploaded",
        "video": "a video file (uploaded or linked)", "note": "an answer the owner saved from their own library",
        "document": "a document (PDF, Office file, e-book, …)", "audio": "an audio recording (podcast, talk, voice memo)"}
CONTEXT_KEYS = ("item", "owner_note")  # facts about the item, not content: not counted as source text


def item_block(reel: Reel) -> str:
    """Where the item came from — facts the writer was given and may use (site, URL, creator, date)."""
    lines = [f"type: {SITE.get(reel.kind, reel.kind)}"]
    if reel.url:
        lines.append(f"url: {reel.url}")
    c = reel.creator
    if c is not None:
        who = f"@{c.handle}" + (f" ({c.display_name})" if c.display_name else "")
        lines.append(f"creator: {who} on {SITE.get(c.platform, c.platform)}")
    if reel.posted_at:
        lines.append(f"posted: {reel.posted_at.date().isoformat()}")
    return "\n".join(lines)


def source_blocks(reel: Reel) -> dict[str, str]:
    """The item's own sources, as plain text blocks (timestamps kept for transcripts), after an <item> block with
    where it came from."""
    out: dict[str, str] = {"item": item_block(reel)}
    if reel.source_title:
        out["original_title"] = _cut(reel.source_title, 500)
    if reel.transcript_segments:
        lines = "\n".join(f"[{int(s.get('start', 0))}s] {s.get('text', '')}" for s in reel.transcript_segments)
        out["transcript"] = _cut(lines, SOURCE_LIMITS["transcript"])
    elif reel.transcript_original:
        out["transcript"] = _cut(reel.transcript_original, SOURCE_LIMITS["transcript"])
    if reel.transcript_en and reel.transcript_en != reel.transcript_original:
        out["transcript_english"] = _cut(reel.transcript_en, SOURCE_LIMITS["transcript_en"])
    if reel.screen_text:
        out["on_screen_text"] = _cut(reel.screen_text, SOURCE_LIMITS["screen_text"])
    if reel.caption:
        out["caption"] = _cut(reel.caption, SOURCE_LIMITS["caption"])
    if said := comment_lines(reel.features):
        out["comments_by_viewers"] = _cut("\n".join(said), SOURCE_LIMITS["comments"])
    if reel.body_text:
        out["body_text"] = _cut(reel.body_text, SOURCE_LIMITS["body_text"])
    parts = ((reel.features or {}).get("long_doc") or {}).get("parts") or []
    if parts:  # a long document: the notes were written from per-part notes on the whole text, not just its opening
        lines = []
        for p in parts:
            lines.append(f"{p.get('where')}: {p.get('summary')}")
            lines += [f"- {x}" for x in p.get("points") or []]
        out["notes_on_each_part"] = _cut("\n".join(lines), SOURCE_LIMITS["parts"])
    craft = ((reel.features or {}).get("craft") or {}).get("how_its_made")
    if craft:
        out["how_it_was_made"] = _cut(craft, SOURCE_LIMITS["how_its_made"])
    from app.vaults import savers

    first = savers(reel)
    if note := reel.note_of(first[0] if first else None):  # the primary saver's note (what understand saw)
        out["owner_note"] = _cut(note, SOURCE_LIMITS["note"])
    return out


def notes_text(reel: Reel) -> str:
    lines = [f"Title: {reel.title or ''}", f"Summary: {reel.summary or ''}", "Insights:"]
    for n, i in enumerate(reel.insights):
        lines.append(f"[{n}] {i.text}")
        if i.question:
            lines.append(f"    Q: {i.question}  A: {i.answer or ''}")
    lines.append("Tags: " + ", ".join(reel.tags or []))
    lines.append("Topic: " + ", ".join(t.name for t in reel.topics))
    return "\n".join(lines)


def build_prompt(sources: dict[str, str], notes: str) -> str:
    from app.prompts import render

    return render("verify", sources=sources, notes=notes)


class Checker(Protocol):
    def check(self, *, sources: dict[str, str], notes: str) -> QualityCheck: ...


class LLMChecker:
    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "fast" task

    def check(self, *, sources, notes):
        from app.ai import structured

        from app.prompts import render

        data = structured(build_prompt(sources, notes), check_schema(), task="fast", model=self.model,
                          system=render("verify_system"))
        return QualityCheck.model_validate(data)


# ---------- policy (pure) ----------

def _by_index(check: QualityCheck, n: int) -> dict[int, InsightCheck]:
    out: dict[int, InsightCheck] = {}
    for c in check.insights:
        if 0 <= c.index < n and c.index not in out:
            out[c.index] = c
    return out


def bad_fraction(check: QualityCheck, n: int) -> float:
    """Share of insights judged unsupported. Vague ones don't count: trimming them needs no re-write."""
    if n == 0:
        return 0.0
    bad = [c for c in _by_index(check, n).values() if c.supported == "no"]
    return len(bad) / n


def needs_retry(check: QualityCheck, n: int, below: int = RETRY_BELOW, bad_frac: float = RETRY_BAD_FRAC) -> bool:
    """Re-write only when the in-place fixes can't help: misleading notes, or many invented insights."""
    return check.score < below or bad_fraction(check, n) > bad_frac


def feedback_text(check: QualityCheck, reel: Reel) -> str:
    lines = [check.critique.strip()] if check.critique.strip() else []
    if not check.title_ok:
        lines.append(f"- The title \"{reel.title}\" is inaccurate or not specific.")
    if not check.summary_ok:
        lines.append("- The summary says things the sources don't, or misses the main point.")
    if not check.tags_ok:
        lines.append("- The tags aren't what the item is about.")
    for idx, c in sorted(_by_index(check, len(reel.insights)).items()):
        if c.supported in ("no", "partly") or c.specific == "no":
            what = {"no": "not supported by the sources", "partly": "partly supported"}.get(c.supported, "vague")
            lines.append(f"- Insight \"{reel.insights[idx].text[:160]}\": {what}. {c.issue}".rstrip())
    return "\n".join(lines)[:3000]


def _has_history(i: Insight) -> bool:
    """Anyone has practised the point or reviewed its Recall card."""
    return bool(i.practices) or any(bool(c.reps) or c.last_reviewed_at is not None for c in i.cards)


MIN_KEEP = 3            # vague points and near-duplicates are trimmed only while at least this many remain
DUP_SIMILARITY = 0.85   # rapidfuzz token_sort_ratio (0-1) at/above which two insights say the same thing


def similarity(a: str, b: str) -> float:
    """0-1 similarity of two insights: rapidfuzz `token_sort_ratio` on lower-cased, punctuation-stripped text, so word
    order and small rewordings ("Losses feel twice as strong as gains" / "…as strong as equivalent gains") still match.
    token_sort (not token_set) so a short point isn't a "duplicate" of a longer one that merely contains its words."""
    from rapidfuzz import fuzz, utils

    return fuzz.token_sort_ratio(a or "", b or "", processor=utils.default_process) / 100


def drop_unsupported(reel: Reel, check: QualityCheck) -> int:
    """Trim the notes: unsupported insights always go; vague ones and near-duplicates go while ≥ MIN_KEEP remain.
    Insights with review/practice history are never removed, and the result is never empty."""
    checks = _by_index(check, len(reel.insights))
    keep = [i for n, i in enumerate(reel.insights)
            if not (n in checks and checks[n].supported == "no") or _has_history(i)]
    if not keep:
        return 0
    vague = {id(i) for n, i in enumerate(reel.insights) if n in checks and checks[n].specific == "no"}
    rank = {"trivia": 0, "supporting": 1, "core": 2}
    for i in sorted([i for i in keep if id(i) in vague], key=lambda i: rank.get(i.importance, 1)):
        if len(keep) > MIN_KEEP and not _has_history(i):
            keep.remove(i)
    for i in list(keep):  # later, less important duplicates go first
        twin = next((o for o in keep if o is not i and keep.index(o) < keep.index(i)
                     and similarity(o.text, i.text) >= DUP_SIMILARITY), None)
        if twin is not None and len(keep) > MIN_KEEP and not _has_history(i):
            keep.remove(i)
    dropped = len(reel.insights) - len(keep)
    if dropped == 0:
        return 0
    reel.insights = keep
    for n, i in enumerate(keep):
        i.position = n
    return dropped


_NUMBER = r"\d+(?:[.,]\d+)*"
_FACT = re.compile(_NUMBER + r"|\b\w*[A-Z]\w*")
MAX_NEW_WORDS = 1  # content words a correction may add (one swapped word); more is a rewrite, which may be wrong itself
# Words that attribute or soften a claim, or glue a sentence back together: free to add.
_SOFT = frozenset("creator author speaker poster video post item says said saying claims claimed claim reports reported "
                  "reportedly describes described according suggests about around roughly nearly some many most often "
                  "with from that this they their them which while when where also then than have been were".split())


def _stem(word: str) -> str:
    return re.sub(r"(ings?|ed|es|s|ly)$", "", word)[:7]


def safe_fix(fixed: str, draft: str, source: str) -> bool:
    """Whether a correction may replace `draft`: it takes something out or softens it. It must stay a full statement
    (not gut the point), bring in no number or name that neither the draft nor the sources have, and add at most
    MAX_NEW_WORDS other words. A sentence's first word may be capitalised."""
    fixed, draft = fixed.strip(), (draft or "").strip()
    least = 0.3 if len(draft) < 120 else 0.5  # a long point has other details worth keeping
    if not fixed or fixed == draft or len(fixed) < least * len(draft) or len(fixed) > 1.2 * len(draft) + 20:
        return False
    known = {w.lower() for w in re.findall(_NUMBER + r"|\w+", f"{draft} {source}")}
    for m in _FACT.finditer(fixed):
        starts = m.start() == 0 or fixed[:m.start()].rstrip(" \"'“‘(").endswith((".", "!", "?", ":"))
        if m[0].lower() not in known and not (starts and m[0][1:].islower()):
            return False
    had = {_stem(w) for w in re.findall(r"[^\W\d]+", draft.lower())}
    new = {w for w in re.findall(r"[^\W\d]{4,}", fixed.lower()) if w not in _SOFT and _stem(w) not in had}
    return len(new) <= MAX_NEW_WORDS


def apply_fixes(reel: Reel, check: QualityCheck, sources: dict[str, str]) -> tuple[set[int], set[str]]:
    """Put the checker's corrections in place. Returns (indexes of corrected insights, corrected fields)."""
    source = " ".join(sources.values())
    points: set[int] = set()
    for n, c in _by_index(check, len(reel.insights)).items():
        i = reel.insights[n]
        same = c.fixed_text.strip() in ("", i.text.strip())  # only the question / answer is wrong
        if c.supported != "partly" or not (same or safe_fix(c.fixed_text, i.text, source)):
            continue
        if not same:
            i.text = c.fixed_text.strip()
            points.add(n)
        # The Recall card changes only as a pair: a new question with the old answer could be wrong.
        q, a = c.fixed_question.strip() or (i.question or ""), c.fixed_answer.strip() or (i.answer or "")
        old = f"{i.question or ''} {i.answer or ''}"
        if q and a and f"{q} {a}" != old and safe_fix(f"{q} {a}", old, f"{source} {i.text}"):
            i.question, i.answer = q, a
            points.add(n)
    fields: set[str] = set()
    for field, ok, fixed in (("title", check.title_ok, check.fixed_title), ("summary", check.summary_ok, check.fixed_summary)):
        if not ok and safe_fix(fixed, getattr(reel, field) or "", source):
            setattr(reel, field, fixed.strip())
            fields.add(field)
    return points, fields


def _issues(check: QualityCheck, checked: list[Insight], kept: list[Insight], fixed: set[str],
            corrected: set[int] = frozenset()) -> list[str]:
    """What's still wrong with the notes as kept: problems with insights that were dropped or corrected, or tags that
    were removed, are already fixed and not listed (nor is the critique, when nothing is left of it)."""
    out = []
    for flag, msg in ((check.title_ok, "title"), (check.summary_ok, "summary"), (check.tags_ok, "tags")):
        if not flag and msg not in fixed:
            out.append(f"{msg} needs work")
    still = {id(i) for i in kept}
    for idx, c in sorted(_by_index(check, len(checked)).items()):
        if id(checked[idx]) in still and idx not in corrected and (c.supported in ("no", "partly") or c.specific == "no"):
            what = c.issue or {"no": "unsupported", "partly": "partly supported"}.get(c.supported, "vague")
            out.append(f"\"{checked[idx].text[:60]}\": {what}"[:200])
    if out and check.critique.strip():
        out.insert(0, check.critique.strip())
    return out[:8]


def fix_labels(reel: Reel, check: QualityCheck) -> bool:
    """Remove the tags / topics the checker named as wrong (cheap, no re-write). Topics the owner chose stay, and
    an item keeps at least one topic. True if every flagged tag was removed."""
    bad = {t.strip().lower() for t in check.bad_tags if t.strip()}
    if bad and reel.tags:
        reel.tags = [t for t in reel.tags if t.lower() not in bad]
    wrong = {t.strip().lower() for t in check.bad_topics if t.strip()}
    if wrong and not reel.topics_locked:
        keep = [t for t in reel.topics if t.name.lower() not in wrong]
        if keep and len(keep) < len(reel.topics):
            reel.topics = keep
    return bool(bad) and not any(t.lower() in bad for t in (reel.tags or []))


def _snapshot_history(reel: Reel) -> list[dict]:
    """Reviewed cards / practice logs of the current insights, so a retry can't lose them."""
    out = []
    for i in reel.insights:
        if _has_history(i):
            out.append({"text": i.text, "importance": i.importance, "question": i.question, "answer": i.answer,
                        "kind": i.kind, "try_it": i.try_it, "at_s": i.at_s,
                        "cards": [{f: getattr(c, f) for f in CARD_FIELDS} for c in i.cards],
                        "practices": [(p.week_start, p.status, p.created_at, p.user_id) for p in i.practices]})
    return out


def _restore_lost_history(reel: Reel, before: list[dict]) -> None:
    """Re-attach any reviewed card / practice log the retry's carry-over didn't match to a new insight."""
    present = {(c.user_id, c.reps, c.last_reviewed_at, c.due_at) for i in reel.insights for c in i.cards}
    practiced = {(p.user_id, p.week_start, p.created_at) for i in reel.insights for p in i.practices}
    for h in before:
        lost_cards = [c for c in h["cards"]
                      if (c["user_id"], c["reps"], c["last_reviewed_at"], c["due_at"]) not in present]
        practice_lost = any((u, w, c) not in practiced for w, _, c, u in h["practices"])
        if not lost_cards and not practice_lost:
            continue
        ins = Insight(position=len(reel.insights), text=h["text"], importance=h["importance"], question=h["question"],
                      answer=h["answer"], kind=h["kind"], try_it=h["try_it"], at_s=h["at_s"])
        ins.cards = [ReviewCard(**c) for c in lost_cards]
        ins.practices = [Practice(week_start=w, status=s, created_at=c, user_id=u) for w, s, c, u in h["practices"]]
        reel.insights.append(ins)


# ---------- step ----------

def verify_step(session: Session, reel: Reel, storage: Storage, checker: Checker | None, analyzer=None,
                options=None) -> None:
    """`analyzer` None = check only (no re-write). `options` = pipeline.steps.verify (thresholds; default built-ins)."""
    if checker is None:
        return
    try:
        _verify(session, reel, storage, checker, analyzer, options)
    except Exception:  # noqa: BLE001 — a check is a bonus; never fail the item for it
        log.exception("verify failed for reel %s; keeping notes unchecked", reel.id)
        session.rollback()


def _verify(session: Session, reel: Reel, storage: Storage, checker: Checker, analyzer, options=None) -> None:
    below = getattr(options, "rewrite_below_score", RETRY_BELOW)
    bad_frac = getattr(options, "rewrite_unsupported_fraction", RETRY_BAD_FRAC)
    rewrite_timeout = getattr(options, "rewrite_timeout_s", RETRY_TIMEOUT_S)
    sources = source_blocks(reel)
    if sum(len(v) for k, v in sources.items() if k not in CONTEXT_KEYS) < MIN_SOURCE_CHARS or not reel.insights:
        return  # nothing to check against (images only) or nothing to check
    check = checker.check(sources=sources, notes=notes_text(reel))
    retried = False
    if analyzer is not None and needs_retry(check, len(reel.insights), below, bad_frac):
        from app.pipeline.understand import understand_step

        history = _snapshot_history(reel)
        feedback = feedback_text(check, reel)
        sp = session.begin_nested()
        try:
            understand_step(session, reel, storage, analyzer, feedback=feedback, timeout=rewrite_timeout)
            _restore_lost_history(reel, history)
            session.flush()
            second = checker.check(sources=source_blocks(reel), notes=notes_text(reel))
        except Exception:  # noqa: BLE001
            log.exception("verify retry failed for reel %s; keeping the first draft", reel.id)
            sp.rollback()
            session.refresh(reel)
        else:
            retried = True
            if second.score > check.score:
                sp.commit()
                check = second
                log.info("reel %s retry improved quality %s", reel.id, second.score)
            else:
                sp.rollback()  # exact restore of the first draft (insights, cards, topics, tags)
                session.refresh(reel)
                log.info("reel %s retry scored %s; kept first draft", reel.id, second.score)
    checked = list(reel.insights)
    corrected, fixed = apply_fixes(reel, check, sources)
    dropped = drop_unsupported(reel, check)
    if fix_labels(reel, check):
        fixed.add("tags")
    issues = _issues(check, checked, list(reel.insights), fixed, corrected)
    reel.features = {**(reel.features or {}), "quality": {
        "score": max(0, min(100, int(check.score))), "issues": issues, "retried": retried,
        "checked_at": datetime.now(timezone.utc).isoformat(), "dropped": dropped,
        "corrected": len(corrected) + len(fixed - {"tags"})}}
    session.flush()
