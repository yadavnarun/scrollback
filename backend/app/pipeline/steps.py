import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.ai.base import ProviderError
from app.models import Job, Reel
from datetime import timedelta

from app.pipeline.fetch import Downloader, DownloadBlocked, DownloadFailed, TemporaryFailure, fetch_step

AUTO_RETRIES = 3
from app.pipeline.index import Embedder, index_step
from app.pipeline.media import media_step
from app.pipeline.transcribe import Transcriber, transcribe_step
from app.pipeline.craft import craft_step
from app.pipeline.understand import Analyzer, understand_step
from app.pipeline.verify import verify_step
from app.pipeline.visual import OcrEngine, ShotDetector, visual_step
from app.storage import Storage

log = logging.getLogger("reel.pipeline")

STEP_ORDER = ["fetch", "media", "visual", "transcribe", "craft", "understand", "verify", "index"]
_SITE = {"instagram": "Instagram", "youtube": "YouTube", "x": "X", "reddit": "Reddit", "hn": "Hacker News",
         "web": "The website"}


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
# reels.error_detail and the log, never into reels.error.
STEP_MESSAGE = {
    "fetch": "Couldn't download this. Check the link, or tap Retry later.",
    "media": "Couldn't open this item's video. Tap Retry, or delete it.",
    "visual": "Couldn't read this item's images or video frames. Tap Retry, or delete it.",
    "transcribe": "Couldn't transcribe this item's audio. Tap Retry.",
    "craft": "Couldn't analyse how this video was made. Tap Retry.",
    "understand": "Couldn't write notes for this item. Tap Retry.",
    "verify": "Couldn't check this item's notes. Tap Retry.",
    "index": "Couldn't add this item to search. Tap Retry.",
}
STEP_DOING = {"fetch": "downloading it", "media": "preparing its video", "visual": "reading its images",
              "transcribe": "transcribing its audio", "craft": "analysing its video", "understand": "writing its notes",
              "verify": "checking its notes", "index": "adding it to search"}
AI_MESSAGE = "Your AI provider couldn't finish this item. Check Settings › AI, then tap Retry."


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
    return STEP_MESSAGE.get(step, "Something went wrong while processing this. Tap Retry, or delete it.")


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
        return "ai"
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
    max_keyframes: int = 10
    long_video_s: float = 900
    synthesizer: object | None = None
    suggester: object | None = None
    notifier: object | None = None
    linker: object | None = None
    analyst: object | None = None
    craft: object | None = None
    verifier: object | None = None


def _run(step: str, session: Session, reel: Reel, deps: Deps) -> None:
    match step:
        case "fetch":
            if reel.kind not in deps.fetchers:
                raise ValueError(f"No fetcher for {reel.kind} items")
            fetch_step(session, reel, deps.storage, deps.fetchers[reel.kind])
        case "media": media_step(session, reel, deps.storage, deps.long_video_s)
        case "visual": visual_step(session, reel, deps.storage, deps.shots, deps.ocr, deps.max_keyframes,
                                   deps.long_video_s)
        case "transcribe": transcribe_step(session, reel, deps.storage, deps.transcriber)
        case "craft": craft_step(session, reel, deps.storage, deps.craft, deps.shots)
        case "understand": understand_step(session, reel, deps.storage, deps.analyzer)
        case "verify": verify_step(session, reel, deps.storage, deps.verifier, deps.analyzer)
        case "index": index_step(session, reel, deps.embedder)
        case _: raise ValueError(f"unknown step {step}")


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
    step = reel.current_step if reel.current_step in STEP_ORDER else "fetch"
    reel.status, reel.error, reel.error_code, reel.error_detail = "processing", None, None, None
    session.commit()
    for step in STEP_ORDER[STEP_ORDER.index(step):]:
        fresh = session.get(Reel, reel_id, populate_existing=True)  # pick up edits made meanwhile (e.g. a note)
        if fresh is None:  # deleted while processing — stop quietly and tidy its files
            _discard_files(deps, reel_id)
            return
        reel = fresh
        reel.current_step = step
        session.commit()
        try:
            t0 = time.monotonic()
            _run(step, session, reel, deps)
            session.commit()
            log.info("reel %s %s %.1fs", reel_id, step, time.monotonic() - t0)
        except Exception as e:  # noqa: BLE001 — recorded on the reel for the owner to see and retry
            session.rollback()
            reel = session.get(Reel, reel_id)
            if reel is None:  # deleted while processing
                _discard_files(deps, reel_id)
                return
            reel.status, reel.current_step = "failed", step
            reel.error = friendly_error(reel.kind, step, e, deps.storage.cookies_path.exists())[:2000]
            reel.error_detail = error_detail(step, e)
            reel.error_code = error_code(reel.kind, step, e)
            log.warning("reel %s failed at %s (%s): %s", reel_id, step, reel.error_code, reel.error_detail,
                        exc_info=not isinstance(e, DownloadFailed))
            retrying = False
            if isinstance(e, TemporaryFailure):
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

                safe_notify(deps.notifier, session, f"Couldn't process a {reel.kind} save",
                            reel.error or "Tap to see what went wrong.", f"/reels/{reel.id}")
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
    from app.synthesis import maybe_enqueue_synthesis

    for topic in reel.topics:
        maybe_enqueue_synthesis(session, topic)
    session.commit()
    from app.notify import safe_notify

    if first_time:
        where = f"Filed under {reel.topics[0].name}" if reel.topics else "Saved"
        safe_notify(deps.notifier, session, where, reel.title or reel.source_title or "New save", f"/reels/{reel.id}")


def retry_reel(session: Session, reel_id: int, from_step: str | None = None) -> Reel | None:
    reel = session.get(Reel, reel_id)
    if reel is None:
        return None
    if from_step:
        reel.current_step = from_step
    reel.status, reel.error, reel.error_code, reel.error_detail = "queued", None, None, None
    reel.features = {**(reel.features or {}), "auto_retries": 0}
    jobs.enqueue(session, reel.id, run_after=datetime.now(timezone.utc))  # runs now, even during an auto-retry wait
    session.commit()
    return reel


def reprocess_all(session: Session, from_step: str = "understand") -> int:
    if from_step not in STEP_ORDER:
        raise ValueError(from_step)
    reels = session.scalars(select(Reel).where(Reel.status == "ready")).all()
    for r in reels:
        r.status, r.current_step = "queued", from_step
        jobs.enqueue(session, r.id)
    session.commit()
    return len(reels)


def handle_job(session: Session, job: Job, deps: Deps) -> None:
    """Run one job of the legacy kind strings. `job` only needs `.kind` and `.reel_id` (app.tasks passes a
    lightweight stand-in; the Procrastinate task names map to these kinds in app.jobs.spec_for)."""
    if job.kind == "process_reel" and job.reel_id:
        process_reel(session, job.reel_id, deps)
    elif job.kind.startswith("digest:") and deps.synthesizer is not None:
        from datetime import date as _date

        from app.digest import build_digest

        build_digest(session, _date.fromisoformat(job.kind.split(":", 1)[1]), deps.synthesizer)
        session.commit()
    elif job.kind.startswith("creator_analysis:") and deps.analyst is not None:
        from app.creators import analyse_creator

        analyse_creator(session, int(job.kind.split(":", 1)[1]), deps.analyst)
        session.commit()
    elif job.kind.startswith("build_profile"):  # self-learning owner profile (build_profile, build_profile:condense)
        from app.profile import run_profile_job

        run_profile_job(session, job.kind, getattr(deps, "profile_writer", None))
        session.commit()
    elif job.kind == "suggest_merges" and deps.suggester is not None:
        from app.tidy import suggest_merges

        suggest_merges(session, deps.suggester)
        session.commit()
    elif job.kind.startswith("synthesize_topic:") and deps.synthesizer is not None:
        from app.synthesis import synthesize_topic

        synthesize_topic(session, int(job.kind.split(":", 1)[1]), deps.synthesizer)
        session.commit()
