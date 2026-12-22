import logging
import time
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.ai.base import ProviderError
from app.models import Job, Reel
from app.pipeline.fetch import Downloader, DownloadBlocked, DownloadFailed, TemporaryFailure
from app.pipeline.index import Embedder
from app.pipeline.registry import BUILTIN_STEPS, StepContext, all_steps, configured_steps, get_step
from app.pipeline.transcribe import Transcriber
from app.pipeline.understand import Analyzer
from app.pipeline.visual import OcrEngine, ShotDetector
from app.storage import Storage

AUTO_RETRIES = 3

log = logging.getLogger("reel.pipeline")

# The built-in steps in their default order. The real per-item list comes from app.pipeline.registry + the config
# (plugins, steps turned off, per-source skips): see configured_steps / item_steps.
STEP_ORDER = [s.name for s in BUILTIN_STEPS]
_SITE = {"instagram": "Instagram", "youtube": "YouTube", "tiktok": "TikTok", "x": "X", "reddit": "Reddit",
         "hn": "Hacker News", "bluesky": "Bluesky", "web": "The website", "document": "The website",
         "audio": "The website"}


def blocked_message(kind: str, cookies_uploaded: bool = True) -> str:
    if kind == "instagram":
        if not cookies_uploaded:
            return ("Instagram only lets signed-in accounts download reels. Add your Instagram cookies in Settings, "
                    "then tap Retry. (If the reel was deleted or is private, delete it here.)")
        return ("Instagram refused the download — your Instagram cookies have probably expired. Upload fresh ones in "
                "Settings, then tap Retry. (If the reel was deleted or is private, delete it here.)")
    return (f"{_SITE.get(kind, 'The site')} refused the download (it may be private, deleted, age-restricted or "
            "rate-limited). Try Retry later.")


BLOCKED_MESSAGE = blocked_message("instagram")


class UnreadableMedia(Exception):
    """The uploaded/downloaded file can't be decoded (not really an image/video). Shown to the owner as is."""


# What the owner sees when a step fails for a reason we didn't word ourselves. Technical detail goes to
# reels.error_detail and the log, never into reels.error. (Plugin steps bring their own `failure` / `doing`.)
STEP_MESSAGE = {s.name: s.failure for s in BUILTIN_STEPS}
STEP_DOING = {s.name: s.doing for s in BUILTIN_STEPS}


def step_message(step: str) -> str | None:
    s = get_step(step)
    return getattr(s, "failure", None) if s is not None else None


def step_doing(step: str | None) -> str:
    s = get_step(step or "")
    return getattr(s, "doing", None) or "processing it"
AI_MESSAGE = "Your AI provider couldn't finish this item. Check Settings › AI, then tap Retry."
AI_SETUP_KINDS = ("not_logged_in", "config", "missing_binary")


def friendly_error(kind: str, step: str, e: Exception, cookies_uploaded: bool = True) -> str:
    """Plain, actionable text for the owner (reels.error). Messages we wrote for the owner (DownloadFailed and
    friends) are used as they are; anything else (library errors, OS errors) gets a per-step message."""
    if isinstance(e, DownloadBlocked):
        return blocked_message(kind, cookies_uploaded)
    if isinstance(e, (DownloadFailed, UnreadableMedia)):
        return str(e)
    if isinstance(e, ProviderError):
        from app.ai.base import plain_message

        return plain_message(e, "process this item")
    if error_code(kind, step, e) == "ai":
        return AI_MESSAGE
    return step_message(step) or "Something went wrong while processing this. Tap Retry, or delete it."


def error_detail(step: str, e: BaseException) -> str:
    """Technical detail for debugging (reels.error_detail): step, exception type and text, any detail and cause."""
    parts = [f"{step}: {type(e).__name__}: {e}"]
    if getattr(e, "detail", None):
        parts.append(f"detail: {e.detail}")
    if e.__cause__ is not None:
        parts.append(f"cause: {type(e.__cause__).__name__}: {e.__cause__}")
    return "\n".join(parts)[:4000]


def error_code(kind: str, step: str, e: Exception) -> str:
    """Machine-readable failure reason so the app can offer the right fix."""
    msg = f"{e} {getattr(e, 'detail', None) or ''}".lower()
    if isinstance(e, TemporaryFailure):
        return "rate_limited"
    if isinstance(e, DownloadBlocked):
        return "ig_login" if kind == "instagram" else "blocked"
    if isinstance(e, ProviderError):
        # No working AI at all (no key / not signed in / CLI missing / bad config): retrying won't help until it's set up.
        return "ai_setup" if e.kind in AI_SETUP_KINDS else "ai"
    if isinstance(e, UnreadableMedia):
        return "unreadable"
    if "reddit app" in msg or "reddit_client" in msg:
        return "reddit_key"
    if any(s in msg for s in ("404", "deleted", "private", "no video", "not available", "isn't available")):
        return "gone"
    if "claude" in msg:
        return "ai"
    if step == "fetch":
        return "fetch"
    return "processing"


@dataclass
class Deps:
    storage: Storage
    fetchers: dict[str, Downloader]
    transcriber: Transcriber
    shots: ShotDetector
    ocr: OcrEngine
    analyzer: Analyzer
    embedder: Embedder
    max_keyframes: int | None = None  # None = the config (pipeline.steps.visual.max_keyframes); set to override
    long_video_s: float | None = None  # None = the config (pipeline.long_video_s)
    synthesizer: object | None = None
    suggester: object | None = None
    notifier: object | None = None
    linker: object | None = None
    analyst: object | None = None
    craft: object | None = None
    verifier: object | None = None
    researcher: object | None = None
    namer: object | None = None
    tag_merger: object | None = None


def item_steps(kind: str, settings=None) -> list[str]:
    """Names of the steps a save of this kind goes through with the current config (for progress in the app)."""
    from app.config import get_settings

    return [st.name for st in configured_steps(kind, settings or get_settings())]


def _start_index(plan: list, current: str | None) -> int:
    """Where to (re)start: the current step if it's in the plan; if it was turned off since, the next planned step
    after it in the global order; otherwise the beginning."""
    names = [st.name for st in plan]
    if current in names:
        return names.index(current)
    order = [st.name for st in all_steps()]
    if current in order:
        pos = order.index(current)
        return next((i for i, n in enumerate(names) if order.index(n) > pos), len(names))
    return 0


def _discard_files(deps: Deps, reel_id: int) -> None:
    import shutil

    shutil.rmtree(deps.storage.root / "reels" / str(reel_id), ignore_errors=True)


def process_reel(session: Session, reel_id: int, deps: Deps) -> None:
    reel = session.get(Reel, reel_id)
    if reel is None:
        return
    if reel.status == "ready" and reel.current_step is None:
        return  # stale job for an item that's already done
    first_time = reel.processed_at is None  # reprocessing shouldn't re-notify or re-link
    from app.config import get_settings

    settings = get_settings()  # read once per job: a config change applies from the next item
    plan = configured_steps(reel.kind, settings)
    start = _start_index(plan, reel.current_step)
    reel.status, reel.error, reel.error_code, reel.error_detail = "processing", None, None, None
    session.commit()
    planned_kind = reel.kind
    side: dict[str, Future] = {}  # work later steps started early on the side lane (Step.begin / starts_with)
    try:
        if not _run_steps(session, reel_id, deps, settings, plan, start, planned_kind, side, first_time):
            return
    finally:
        _settle(side)
    _finish(session, reel_id, deps, first_time)


def _begin_alongside(session: Session, reel: Reel, deps: Deps, settings, step: str, later: list,
                     side: dict[str, Future]) -> None:
    """Start the background part of later steps that run alongside `step` (pipeline.overlap)."""
    for nx in later:
        if getattr(nx, "starts_with", None) != step or nx.name in side or not callable(getattr(nx, "begin", None)):
            continue
        options = settings.pipeline.step(nx.name)
        try:
            if not nx.applies_to(reel, options):
                continue
            fut = nx.begin(StepContext(session=session, item=reel, storage=deps.storage, deps=deps, options=options,
                                       settings=settings))
        except Exception:  # noqa: BLE001 — it runs (and fails, if it must) in its own turn instead
            log.warning("reel %s: couldn't start %s early; it'll run in its turn", reel.id, nx.name, exc_info=True)
            session.rollback()  # nothing pending (current_step was just committed); clears a failed query
            continue
        if fut is not None:
            side[nx.name] = fut


def _settle(side: dict[str, Future]) -> None:
    """Wait for side-lane work nobody collected (the item failed or was deleted meanwhile): the next job must not
    start while it still runs. Its result or error is dropped."""
    for fut in side.values():
        if not fut.cancel():
            try:
                fut.result()
            except Exception:  # noqa: BLE001
                pass
    side.clear()


def _run_steps(session: Session, reel_id: int, deps: Deps, settings, plan: list, start: int, planned_kind: str,
               side: dict[str, Future], first_time: bool) -> bool:
    """Run the plan from `start`. True = every step done; False = the item failed or is gone (already recorded)."""
    overlap = getattr(settings.pipeline, "overlap", True)
    i = start
    while i < len(plan):
        st = plan[i]
        i += 1
        step = st.name
        fresh = session.get(Reel, reel_id, populate_existing=True)  # pick up edits made meanwhile (e.g. a note)
        if fresh is None:  # deleted while processing — stop quietly and tidy its files
            _discard_files(deps, reel_id)
            return False
        reel = fresh
        reel.current_step = step
        session.commit()
        try:
            t0 = time.monotonic()
            options = settings.pipeline.step(step)
            if not st.applies_to(reel, options):
                log.info("reel %s %s skipped (doesn't apply)", reel_id, step)
                _settle({step: side.pop(step)} if step in side else {})
                continue
            if overlap:
                _begin_alongside(session, reel, deps, settings, step, plan[i:], side)
            st.run(StepContext(session=session, item=reel, storage=deps.storage, deps=deps, options=options,
                               settings=settings, pending=side.pop(step, None)))
            session.commit()
            log.info("reel %s %s %.1fs", reel_id, step, time.monotonic() - t0)
            if reel.kind != planned_kind:  # a link turned out to be a document/audio file: follow that kind's plan
                planned_kind = reel.kind
                plan = configured_steps(reel.kind, settings)
                order = [s.name for s in all_steps()]
                i = next((n for n, s in enumerate(plan) if order.index(s.name) > order.index(step)), len(plan))
        except Exception as e:  # noqa: BLE001 — recorded on the reel for the owner to see and retry
            session.rollback()
            reel = session.get(Reel, reel_id)
            if reel is None:  # deleted while processing
                _discard_files(deps, reel_id)
                return False
            reel.status, reel.current_step = "failed", step
            reel.error = friendly_error(reel.kind, step, e, deps.storage.cookies_path.exists())[:2000]
            reel.error_detail = error_detail(step, e)
            reel.error_code = error_code(reel.kind, step, e)
            log.warning("reel %s failed at %s (%s): %s", reel_id, step, reel.error_code, reel.error_detail,
                        exc_info=not isinstance(e, DownloadFailed))
            retrying = False
            if isinstance(e, ProviderError) and e.kind == "rate_limited":
                # The AI's usage limit ran out: pick up again once it lifts (the CLI says when), however long that is.
                from app.ai.base import limit_resets_at

                now = datetime.now(timezone.utc)
                at = limit_resets_at(str(e))
                at = at + timedelta(minutes=2) if at and at > now else now + timedelta(minutes=30)
                retrying = True
                jobs.enqueue(session, reel.id, run_after=at)
                from zoneinfo import ZoneInfo

                local = at.astimezone(ZoneInfo(settings.timezone)) if getattr(settings, "timezone", None) else at
                reel.error = (f"Your AI provider's usage limit was reached. This save continues by itself on "
                              f"{local.strftime('%-d %b at %-I:%M %p')}.")
            elif isinstance(e, TemporaryFailure):
                tries = (reel.features or {}).get("auto_retries", 0)
                if tries < AUTO_RETRIES:
                    retrying = True
                    delay = timedelta(minutes=10 * 2 ** tries)
                    reel.features = {**(reel.features or {}), "auto_retries": tries + 1}
                    jobs.enqueue(session, reel.id, run_after=datetime.now(timezone.utc) + delay)
                    reel.error = f"{reel.error} Retrying automatically in {int(delay.total_seconds() // 60)} min."
            session.commit()
            if not retrying and first_time:  # an automatic retry is scheduled, or it's a reprocess — stay quiet
                from app.notify import safe_notify

                from app.vaults import savers

                safe_notify(deps.notifier, session, f"Couldn't process a {reel.kind} save",
                            reel.error or "Tap to see what went wrong.", f"/reels/{reel.id}", user_ids=savers(reel))
            return False
    return True


def _finish(session: Session, reel_id: int, deps: Deps, first_time: bool) -> None:
    """Every step done: mark it ready, then the bonuses (connections, Deeper, topic write-ups, the notification)."""
    reel = session.get(Reel, reel_id)
    if reel is None:
        return
    reel.status, reel.current_step, reel.processed_at = "ready", None, datetime.now(timezone.utc)
    if (reel.features or {}).get("auto_retries"):
        reel.features = {**reel.features, "auto_retries": 0}
    session.commit()
    from app.models import ReelLink

    has_links = session.scalar(select(ReelLink.id).where(ReelLink.reel_id == reel.id).limit(1)) is not None
    if deps.linker is not None and reel.insights and (first_time or not has_links):  # nothing to connect without notes
        try:
            from app.connect import connect_step

            t0 = time.monotonic()
            connect_step(session, reel, deps.linker)
            session.commit()
            log.info("reel %s connect %.1fs", reel_id, time.monotonic() - t0)
        except Exception:  # noqa: BLE001 — connections are a bonus; never fail the item for them
            log.exception("connections failed for reel %s", reel.id)
            session.rollback()
            reel = session.get(Reel, reel_id)
    if getattr(deps, "researcher", None) is not None and reel.insights:
        from app.research import auto_research_due, queue_item

        try:
            if auto_research_due(session, reel):
                queue_item(session, reel)
                session.commit()
        except Exception:  # noqa: BLE001 — Deeper is a bonus; never fail the item for it
            log.exception("couldn't queue research for reel %s", reel.id)
            session.rollback()
            reel = session.get(Reel, reel_id)
    from app.synthesis import maybe_enqueue_synthesis

    for topic in reel.topics:
        for vault_id in sorted({vi.vault_id for vi in reel.vault_items}):
            maybe_enqueue_synthesis(session, topic, vault_id)
    session.commit()
    from app.notify import safe_notify

    if first_time:
        where = f"Filed under {reel.topics[0].name}" if reel.topics else "Saved"
        from app.vaults import savers

        safe_notify(deps.notifier, session, where, reel.title or reel.source_title or "New save", f"/reels/{reel.id}",
                    user_ids=savers(reel))


def _forget_reuse(features: dict | None, from_step: str | None) -> dict:
    """Asked to redo the edit analysis itself: don't let craft reuse its last result (it does when the video and
    words are unchanged, so reprocessing the notes doesn't pay for craft again)."""
    feats = dict(features or {})
    if from_step == "craft":
        feats.pop("craft_key", None)
    return feats


def retry_reel(session: Session, reel_id: int, from_step: str | None = None,
               priority: int | None = None) -> Reel | None:
    reel = session.get(Reel, reel_id)
    if reel is None:
        return None
    if from_step:
        reel.current_step = from_step
    reel.status, reel.error, reel.error_code, reel.error_detail = "queued", None, None, None
    reel.features = {**_forget_reuse(reel.features, from_step), "auto_retries": 0}
    # runs now, even during an auto-retry wait
    jobs.enqueue(session, reel.id, run_after=datetime.now(timezone.utc), priority=priority)
    session.commit()
    return reel


def can_retry(reel: Reel, settings) -> bool:
    """Whether trying a failed save again could work without the user changing something first."""
    if reel.error_code == "gone":
        return False
    return reel.error_code != "reddit_key" or bool(settings.reddit_client_id and settings.reddit_client_secret)


def reprocess_all(session: Session, from_step: str = "understand") -> int:
    if get_step(from_step) is None:
        raise ValueError(from_step)
    reels = session.scalars(select(Reel).where(Reel.status == "ready")).all()
    for r in reels:
        r.status, r.current_step = "queued", from_step
        if from_step == "craft":
            r.features = _forget_reuse(r.features, from_step)
        jobs.enqueue(session, r.id, priority=jobs.IMPORT_PRIORITY)  # behind anything shared meanwhile
    session.commit()
    return len(reels)


def handle_job(session: Session, job: Job, deps: Deps) -> None:
    """Run one job of the legacy kind strings. `job` only needs `.kind` and `.reel_id` (app.tasks passes a
    lightweight stand-in; the Procrastinate task names map to these kinds in app.jobs.spec_for)."""
    from app.jobs import _at

    if job.kind == "process_reel" and job.reel_id:
        process_reel(session, job.reel_id, deps)
    elif job.kind.startswith("digest:") and deps.synthesizer is not None:
        from datetime import date as _date

        from app.digest import build_digest

        week, vault_id = _at(job.kind.split(":", 1)[1])
        build_digest(session, _date.fromisoformat(week), deps.synthesizer, vault_id=vault_id)
        session.commit()
    elif job.kind.startswith("creator_analysis:") and deps.analyst is not None:
        from app.creators import analyse_creator

        analyse_creator(session, int(job.kind.split(":", 1)[1]), deps.analyst)
        session.commit()
    elif job.kind.startswith("build_profile"):  # self-learning profile (build_profile[:condense][@user])
        from app.profile import run_profile_job

        run_profile_job(session, job.kind, getattr(deps, "profile_writer", None))
        session.commit()
    elif job.kind == "suggest_merges" and deps.suggester is not None:
        from app.tidy import suggest_merges

        suggest_merges(session, deps.suggester)
        session.commit()
    elif job.kind.startswith("build_themes"):
        from app.jobs import _at as _uid
        from app.themes import build_themes

        build_themes(session, _uid(job.kind)[1], deps)
        session.commit()
    elif job.kind.startswith("research:") and getattr(deps, "researcher", None) is not None:
        from app.research import research_item

        research_item(session, int(job.kind.split(":", 1)[1]), deps.researcher, deps.embedder)
        session.commit()
    elif job.kind.startswith("research_node:") and getattr(deps, "researcher", None) is not None:
        from app.research import research_node

        research_node(session, int(job.kind.split(":", 1)[1]), deps.researcher, deps.embedder)
        session.commit()
    elif job.kind.startswith("synthesize_topic:") and deps.synthesizer is not None:
        from app.synthesis import synthesize_topic

        topic_id, vault_id = _at(job.kind.split(":", 1)[1])
        synthesize_topic(session, int(topic_id), deps.synthesizer, vault_id=vault_id)
        session.commit()
