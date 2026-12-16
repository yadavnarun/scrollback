"""Procrastinate tasks: one per job kind, plus the periodic chores. Loaded by the worker (app.jobs.queue's
import_paths); the API only defers by task name through app.jobs.enqueue, so it never imports this module.

Every task runs its work on ONE long-lived thread per worker process (`_JOB_THREAD`): the ML models (MLX Whisper,
torch, ONNX) are loaded once and always used from the same thread, as in the old single-threaded worker loop
(MLX keeps per-thread GPU streams). Each worker process runs one job at a time (concurrency=1).

Retries: a task is retried (exponential backoff 10s, 100s) only for transient database errors; any other
exception fails the job at once, as before. Errors inside an item's pipeline steps never reach here: process_reel
records them on the item (status/error/error_code) and schedules its own rate-limit retries (app.pipeline.steps).
If a process_reel job does fail for good, its item is marked failed so it never sits at "processing" forever.
"""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import psycopg
import sqlalchemy.exc
from procrastinate import JobContext, RetryStrategy

from app.jobs import DEFAULT_QUEUE, MAINTENANCE_QUEUE, MAX_ATTEMPTS, beat, kind_of, queue, recover_stalled_jobs

log = logging.getLogger("reel.tasks")

TRANSIENT = RetryStrategy(
    max_attempts=MAX_ATTEMPTS - 1, exponential_wait=10,
    retry_exceptions={sqlalchemy.exc.OperationalError, sqlalchemy.exc.InterfaceError, psycopg.OperationalError},
)
_JOB_THREAD = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reel-job")
_deps = None


def get_deps():
    """Pipeline dependencies (models, AI clients), built once per worker process on the job thread."""
    global _deps
    if _deps is None:
        from app.worker import build_deps

        _deps = build_deps()
    return _deps


async def on_job_thread(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(_JOB_THREAD, fn, *args)


def run_kind(kind: str, reel_id: int | None = None) -> None:
    from app.db import session_factory
    from app.pipeline.steps import handle_job

    with session_factory()() as s:
        deps = get_deps()
        if kind in ("process_reel", "quick_import") and reel_id:
            from app.importer import quick_process, route_item

            kind, deps = route_item(s, kind, reel_id, deps)  # bulk imports: quick items, no per-item pushes
            if kind == "quick_import":
                quick_process(s, reel_id, deps)
                s.commit()
                return
        handle_job(s, SimpleNamespace(kind=kind, reel_id=reel_id), deps)
        s.commit()


async def _run(task: str, **kwargs) -> None:
    await on_job_thread(run_kind, *kind_of(task, kwargs))


def _mark_reel_failed(reel_id: int, e: BaseException) -> None:
    from app.db import session_factory
    from app.models import Reel

    with session_factory()() as s:
        if (reel := s.get(Reel, reel_id)) and reel.status != "ready":
            from app.pipeline.steps import error_detail

            step = reel.current_step or "processing"
            reel.status, reel.error_code = "failed", "processing"
            reel.error = "Processing stopped because the app couldn't reach its database. Tap Retry."
            reel.error_detail = error_detail(step, e)
            s.commit()


@queue.task(name="process_reel", queue=DEFAULT_QUEUE, retry=TRANSIENT, pass_context=True)
async def process_reel(context: JobContext, reel_id: int) -> None:
    try:
        await _run("process_reel", reel_id=reel_id)
    except Exception as e:
        if TRANSIENT.get_retry_decision(exception=e, job=context.job) is None:  # final failure
            await on_job_thread(_mark_reel_failed, reel_id, e)
        raise


@queue.task(name="quick_import", queue=DEFAULT_QUEUE, retry=TRANSIENT, pass_context=True)
async def quick_import(context: JobContext, reel_id: int) -> None:
    """A bulk-imported save in quick mode: fetched and indexed only (app.importer.quick_process)."""
    try:
        await _run("quick_import", reel_id=reel_id)
    except Exception as e:
        if TRANSIENT.get_retry_decision(exception=e, job=context.job) is None:  # final failure
            await on_job_thread(_mark_reel_failed, reel_id, e)
        raise


@queue.task(name="build_digest", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def build_digest(week_start: str, vault_id: int | None = None) -> None:
    await _run("build_digest", week_start=week_start, vault_id=vault_id)


@queue.task(name="analyse_creator", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def analyse_creator(creator_id: int) -> None:
    await _run("analyse_creator", creator_id=creator_id)


@queue.task(name="synthesize_topic", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def synthesize_topic(topic_id: int, vault_id: int | None = None) -> None:
    await _run("synthesize_topic", topic_id=topic_id, vault_id=vault_id)


@queue.task(name="build_profile", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def build_profile(condense: bool = False, user_id: int | None = None) -> None:
    await _run("build_profile", condense=condense, user_id=user_id)


@queue.task(name="build_themes", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def build_themes(user_id: int | None = None) -> None:
    await _run("build_themes", user_id=user_id)


@queue.task(name="research_item", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def research_item(item_id: int) -> None:
    await _run("research_item", item_id=item_id)


@queue.task(name="research_node", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def research_node(node_id: int) -> None:
    await _run("research_node", node_id=node_id)


@queue.task(name="suggest_merges", queue=DEFAULT_QUEUE, retry=TRANSIENT)
async def suggest_merges() -> None:
    await _run("suggest_merges")


# ---------- periodic chores ----------

def run_maintenance() -> None:
    """Hourly chores (backups, reindex after a model switch, tidy suggestions, weekly digest, creator polling,
    recall reminder) — the old worker's idle-time maintenance."""
    from app.backup import maybe_backup
    from app.config import get_settings
    from app.creators import poll_due_creators, refresh_instagram_metrics
    from app.db import session_factory
    from app.digest import enqueue_due_digest
    from app.notify import WebPushNotifier, maybe_send_recall_reminder
    from app.pipeline.index import FastEmbedder, reindex_all_missing
    from app.search_models import embed_model
    from app.tidy import enqueue_maintenance

    s = get_settings()
    maybe_backup(s.data_dir.resolve())
    with session_factory()() as session:
        reindex_all_missing(session, FastEmbedder(embed_model()), on_batch=lambda: beat(s.data_dir))
        enqueue_maintenance(session)
        enqueue_due_digest(session)
        session.commit()
        try:
            from app.themes import enqueue_due_themes

            enqueue_due_themes(session)
            session.commit()
        except Exception:  # noqa: BLE001
            session.rollback()
            log.exception("queueing themes failed")
        try:
            poll_due_creators(session, WebPushNotifier())
            refresh_instagram_metrics(session)
        except Exception:  # noqa: BLE001
            session.rollback()
            log.exception("creator polling failed")
        maybe_send_recall_reminder(session, WebPushNotifier())
        session.commit()
        try:
            from app.obsidian import sync_obsidian

            sync_obsidian(session)
        except Exception:  # noqa: BLE001 — a missing/unwritable folder must not stop the other chores
            log.exception("obsidian sync failed")


@queue.periodic(cron="5 * * * *", periodic_id="hourly", queueing_lock="maintenance")
@queue.task(name="maintenance", queue=MAINTENANCE_QUEUE, lock="maintenance")
async def maintenance(timestamp: int | None = None) -> None:
    await on_job_thread(run_maintenance)


@queue.task(name="recover_stalled_jobs", queue=DEFAULT_QUEUE, pass_context=True, priority=100)
async def recover_stalled(context: JobContext, timestamp: int | None = None) -> None:
    """Re-queue (or, after MAX_ATTEMPTS, fail) jobs whose worker died. No longer periodic: every worker now runs
    this check on its own event loop every few seconds (app.worker._watch_forever), so it can't wait behind a backlog
    of items. Kept registered (high priority) so a job deferred by an older version still runs."""
    if n := await recover_stalled_jobs(context.app):
        log.warning("recovered %s stalled job(s)", n)


@queue.periodic(cron="17 4 * * *", periodic_id="daily", queueing_lock="cleanup_jobs")
@queue.task(name="cleanup_jobs", queue=MAINTENANCE_QUEUE, pass_context=True)
async def cleanup_jobs(context: JobContext, timestamp: int | None = None) -> None:
    """Forget finished jobs after two weeks (failed ones too), so the queue tables stay small."""
    await context.app.job_manager.delete_old_jobs(nb_hours=24 * 14, include_failed=True, include_cancelled=True,
                                                  include_aborted=True)
