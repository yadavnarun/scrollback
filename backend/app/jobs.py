"""Background job queue, on Procrastinate (PostgreSQL task queue).

The rest of the app keeps calling the old helpers:

- `enqueue(session, reel_id, kind="process_reel", run_after=None)` — queues one job. It runs on the caller's own
  database connection inside a savepoint, so the job is part of the caller's transaction: it becomes visible to
  workers only when the caller commits, and vanishes if the caller rolls back. Enqueuing the same kind for the
  same item while one is still waiting returns that waiting job (Procrastinate `queueing_lock`); passing
  `run_after` then moves it to that time (a manual Retry during an automatic-retry wait runs now).
- `app.models.Job` is a read-only view (`job_queue`) over `procrastinate_jobs` with the old column names/statuses
  (pending / running / done / failed), so status checks such as "is the profile being rebuilt?" still work.
- `worker_alive(data_dir)` / `beat(data_dir)` — the worker's heartbeat file, as before.

Job kinds (strings, as before) map to Procrastinate tasks in `KINDS`; the tasks themselves live in `app.tasks`
(imported only by the worker). Each task also takes a `lock`, so two workers never process the same item (or
rebuild the same topic/profile) at once.

Crash handling replaces the old STALE_AFTER/requeue_interrupted: Procrastinate workers heartbeat into
`procrastinate_workers` every 10 s; `recover_stalled_jobs` re-queues jobs whose worker died. It runs
- in every worker process, on the event loop next to the job thread, every WATCHDOG_EVERY_S (so it never waits
  behind queued items, whatever the backlog) — a worker silent for STALLED_AFTER_S counts as dead;
- when a worker starts: workers registered from this machine whose process no longer exists (`reap_dead_workers`,
  via the small registry in DATA_DIR/workers/) are dropped at once, so a worker that crashed and was restarted by
  deploy/run.sh gets its job back within seconds instead of waiting for the heartbeat timeout;
- at start-up before any worker runs (`python -m app.worker --recover`, deploy/run.sh).
A job whose worker died MAX_ATTEMPTS times is failed and its item marked failed. A restart (start-up recovery) is
not counted as a strike.
"""
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import procrastinate
from procrastinate import exceptions as pexc
from procrastinate.jobs import Status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings

log = logging.getLogger("reel.jobs")

MAX_ATTEMPTS = 3              # a job whose worker dies this many times is given up on
HEARTBEAT_EVERY_S = 10        # Procrastinate worker heartbeat (procrastinate_workers.last_heartbeat)
STALLED_AFTER_S = 60          # a worker silent this long (6 missed heartbeats) is dead
WATCHDOG_EVERY_S = 15         # how often each worker looks for jobs of dead workers
HEARTBEAT = "worker.heartbeat"
DEFAULT_QUEUE = "default"     # item processing and on-demand jobs: every worker
MAINTENANCE_QUEUE = "maintenance"  # hourly chores: only the main worker (REEL_WORKER_ROLE != helper)
IMPORT_PRIORITY = -20         # bulk-imported saves wait behind new shares (0), themes (-5) and research (-10)


def conninfo(database_url: str | None = None) -> str:
    """libpq URL for Procrastinate: the app's SQLAlchemy URL without the `+psycopg` driver suffix."""
    url = database_url or get_settings().database_url
    scheme, rest = url.split("://", 1)
    return f"{scheme.split('+', 1)[0]}://{rest}"


queue = procrastinate.App(
    connector=procrastinate.PsycopgConnector(conninfo=conninfo(), min_size=1, max_size=4),
    import_paths=["app.tasks"],
)


@dataclass(frozen=True)
class Spec:
    task: str
    kwargs: dict
    lock: str
    queueing_lock: str
    priority: int = 0  # higher runs first; research waits behind saves


def _at(arg: str) -> tuple[str, int | None]:
    """'2026-11-30@3' -> ('2026-11-30', 3): per-vault and per-user jobs carry their vault/user after '@'."""
    head, _, tail = arg.partition("@")
    return head, (int(tail) if tail else None)


def spec_for(kind: str, reel_id: int | None) -> Spec:
    """Legacy job kind string -> Procrastinate task, kwargs and locks. The `job_queue` view (migrations 0017, 0021)
    maps task + kwargs back to the kind string; keep the two in step. Per-vault / per-user kinds end in '@<id>'
    (digest:<week>@<vault>, synthesize_topic:<topic>@<vault>, build_profile[:condense]@<user>)."""
    qlock = kind if reel_id is None else f"{kind}:{reel_id}"
    if kind == "process_reel":
        if reel_id is None:
            raise ValueError("process_reel needs a reel_id")
        return Spec("process_reel", {"reel_id": reel_id}, f"reel:{reel_id}", qlock)
    if kind == "quick_import":  # a bulk-imported save, fetched and indexed only (app/importer.py)
        if reel_id is None:
            raise ValueError("quick_import needs a reel_id")
        return Spec("quick_import", {"reel_id": reel_id}, f"reel:{reel_id}", qlock, priority=IMPORT_PRIORITY)
    name, _, arg = kind.partition(":")
    if name.startswith("build_profile"):  # build_profile@3, build_profile:condense@3
        name, _, uid = kind.partition("@")
        condense = name == "build_profile:condense"
        kwargs = {"condense": condense} | ({"user_id": int(uid)} if uid else {})
        return Spec("build_profile", kwargs, f"profile:{uid}" if uid else "profile", qlock)
    if name.startswith("build_themes"):  # build_themes@3: tidy tags, then recompute that user's themes
        _, _, uid = kind.partition("@")
        return Spec("build_themes", {"user_id": int(uid)} if uid else {}, f"themes:{uid}", qlock, priority=-5)
    match name:
        case "digest":
            week, vid = _at(arg)
            return Spec("build_digest", {"week_start": week} | ({"vault_id": vid} if vid else {}),
                        f"digest:{vid}" if vid else "digest", qlock)
        case "creator_analysis":
            return Spec("analyse_creator", {"creator_id": int(arg)}, f"creator:{arg}", qlock)
        case "synthesize_topic":
            tid, vid = _at(arg)
            return Spec("synthesize_topic", {"topic_id": int(tid)} | ({"vault_id": vid} if vid else {}),
                        f"topic:{tid}:{vid}" if vid else f"topic:{tid}", qlock)
        case "suggest_merges":
            return Spec("suggest_merges", {}, "suggest_merges", qlock)
        case "research":  # Deeper for one save; `item_id`, not `reel_id`, so it never counts as the item's processing
            return Spec("research_item", {"item_id": int(arg)}, f"research:{arg}", qlock, priority=-10)
        case "research_node":
            return Spec("research_node", {"node_id": int(arg)}, f"research_node:{arg}", qlock, priority=-10)
    raise ValueError(f"unknown job kind {kind!r}")


def kind_of(task: str, kwargs: dict) -> tuple[str, int | None]:
    """Inverse of spec_for: (kind, reel_id) for a task and its kwargs."""
    def at(key):
        return f"@{kwargs[key]}" if kwargs.get(key) is not None else ""
    match task:
        case "process_reel": return "process_reel", kwargs["reel_id"]
        case "quick_import": return "quick_import", kwargs["reel_id"]
        case "build_digest": return f"digest:{kwargs['week_start']}{at('vault_id')}", None
        case "analyse_creator": return f"creator_analysis:{kwargs['creator_id']}", None
        case "synthesize_topic": return f"synthesize_topic:{kwargs['topic_id']}{at('vault_id')}", None
        case "build_themes": return "build_themes" + at("user_id"), None
        case "research_item": return f"research:{kwargs['item_id']}", None
        case "research_node": return f"research_node:{kwargs['node_id']}", None
        case "build_profile":
            return ("build_profile:condense" if kwargs.get("condense") else "build_profile") + at("user_id"), None
    return task, None


def enqueue(session: Session, reel_id: int | None, kind: str = "process_reel", run_after: datetime | None = None,
            priority: int | None = None):
    """Queue a job in the caller's transaction (see module docstring). Returns the `Job` (view row). `priority`
    overrides the kind's own (higher runs first; bulk imports use IMPORT_PRIORITY)."""
    from app.models import Job

    spec = spec_for(kind, reel_id)
    if priority is not None:
        spec = Spec(spec.task, spec.kwargs, spec.lock, spec.queueing_lock, priority)
    session.flush()
    job_id = None
    try:
        with session.begin_nested():  # a duplicate's unique violation must not abort the caller's transaction
            raw = session.connection().connection.driver_connection  # this transaction's psycopg connection
            job_id = queue.configure_task(
                name=spec.task, queue=DEFAULT_QUEUE, lock=spec.lock, queueing_lock=spec.queueing_lock,
                schedule_at=run_after, priority=spec.priority, connection=raw,
            ).defer(**spec.kwargs)
    except pexc.AlreadyEnqueued:
        job_id = session.scalar(text("SELECT id FROM procrastinate_jobs WHERE queueing_lock = :q AND status = 'todo'"),
                                {"q": spec.queueing_lock})
        if job_id is not None and run_after is not None:
            session.execute(text("UPDATE procrastinate_jobs SET scheduled_at = :at WHERE id = :id AND status = 'todo'"),
                            {"at": run_after, "id": job_id})
    if job_id is None:  # the waiting job started meanwhile: queue a fresh one behind it
        return enqueue(session, reel_id, kind, run_after, priority)
    return session.get(Job, job_id, populate_existing=True)


# ---------- heartbeat (Settings shows whether the worker is running) ----------

def beat(data_dir) -> None:
    p = Path(data_dir) / HEARTBEAT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.touch()


def worker_alive(data_dir, max_age_s: float = 120) -> bool:
    p = Path(data_dir) / HEARTBEAT
    return p.exists() and time.time() - p.stat().st_mtime < max_age_s


# ---------- crashed / interrupted jobs ----------

def _crash_message(attempts: int, step: str | None) -> str:
    from app.pipeline.steps import step_doing

    doing = step_doing(step)
    return f"Processing kept stopping while {doing} ({attempts} tries). Tap Retry, or delete it."


def _fail_reel_after_crashes(reel_id: int, attempts: int) -> None:
    from app.db import session_factory
    from app.models import Reel

    with session_factory()() as s:
        if reel := s.get(Reel, reel_id):
            reel.status, reel.error = "failed", _crash_message(attempts, reel.current_step)
            reel.error_code, reel.error_detail = "processing", f"worker died {attempts} times at step {reel.current_step}"
            s.commit()


async def recover_stalled_jobs(app: procrastinate.App, *, startup: bool = False) -> int:
    """Re-queue jobs whose worker died. `startup=True` is for the moment before any worker runs (deploy/run.sh):
    every running job was cut off by the restart, so it is re-queued at once and without a strike."""
    import asyncio

    jm = app.job_manager
    if startup:
        await jm.prune_stalled_workers(0)  # no worker is running yet: every registered one is gone
    stalled = await jm.get_stalled_jobs(seconds_since_heartbeat=0 if startup else STALLED_AFTER_S)
    n = 0
    for job in stalled:
        n += 1
        if startup:
            await jm.retry_job(job)  # attempts + 1 …
            await app.connector.execute_query_async(  # … taken back: a restart is not the job's fault
                "UPDATE procrastinate_jobs SET attempts = GREATEST(attempts - 1, 0) WHERE id = %(id)s", id=job.id)
            continue
        strikes = job.attempts + 1
        if strikes >= MAX_ATTEMPTS:
            log.error("job %s (%s) crashed its worker %s times; giving up", job.id, job.task_name, strikes)
            try:
                await jm.finish_job(job, status=Status.FAILED, delete_job=False)
            except Exception:  # noqa: BLE001 — another worker's watchdog got to it first
                n -= 1
                continue
            if job.task_name in ("process_reel", "quick_import") and job.task_kwargs.get("reel_id"):
                await asyncio.to_thread(_fail_reel_after_crashes, job.task_kwargs["reel_id"], strikes)
        else:
            try:
                await jm.retry_job(job, retry_at=datetime.now(timezone.utc))
            except Exception:  # noqa: BLE001 — another worker's watchdog re-queued it first (no longer 'doing')
                n -= 1
                continue
            log.warning("job %s (%s) lost its worker; retrying (strike %s)", job.id, job.task_name, strikes)
    return n


# ---------- which worker is which process (fast recovery after a crash) ----------

_PROCESS_ID = __import__("uuid").uuid4().hex  # tells this process from an earlier one that had the same pid


def _registry(data_dir=None) -> Path:
    return Path(data_dir or get_settings().data_dir).resolve() / "workers"


def register_worker_process(worker_id: int, data_dir=None) -> Path:
    """Record that Procrastinate worker `worker_id` is this process, so a restarted worker can tell it died."""
    import json
    import os
    import socket

    d = _registry(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{worker_id}.json"
    p.write_text(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "process": _PROCESS_ID}))
    return p


def _pid_alive(pid: int) -> bool:
    import os

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # exists, owned by someone else
        return True
    return True


async def reap_dead_workers(app: procrastinate.App, data_dir=None) -> list[int]:
    """Drop the registrations of workers started on this machine whose process is gone (crashed, killed), so their
    running jobs count as stalled now rather than after STALLED_AFTER_S. Safe while other workers are running:
    only workers whose pid no longer exists are touched. Returns the pruned worker ids."""
    import json
    import os
    import socket

    d = _registry(data_dir)
    if not d.is_dir():
        return []
    host, dead = socket.gethostname(), []
    for p in d.glob("*.json"):
        try:
            info, wid = json.loads(p.read_text()), int(p.stem)
        except (ValueError, OSError):
            p.unlink(missing_ok=True)
            continue
        pid = int(info.get("pid", 0))
        # Our own pid in a file another process wrote: that process is gone and we reuse its pid, as a container
        # restarted in place does (Docker gives the worker the same pid, often 1, and keeps the hostname).
        reused = pid == os.getpid() and info.get("process") not in (None, _PROCESS_ID)
        if info.get("host") != host or (not reused and _pid_alive(pid)):
            continue
        await app.connector.execute_query_async("DELETE FROM procrastinate_workers WHERE id = %(id)s", id=wid)
        p.unlink(missing_ok=True)
        dead.append(wid)
    if dead:
        log.warning("workers %s died; recovering their jobs now", dead)
    return dead
