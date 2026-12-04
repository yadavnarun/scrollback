"""The job queue (Procrastinate): transactional enqueue, dedupe and locks, the worker running tasks, retries,
crash recovery and the periodic chores."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy.exc
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import sessionmaker

from app import jobs
from app.models import Job, Reel
from tests.fakes import set_job_state

KINDS = [("process_reel", 1), ("digest:2026-11-30", None), ("creator_analysis:7", None), ("synthesize_topic:3", None),
         ("build_profile", None), ("build_profile:condense", None), ("suggest_merges", None)]


def _reel(session, code="J1", **kw):
    r = Reel(source_key=code, url=f"https://www.instagram.com/reel/{code}/", **kw)
    session.add(r)
    session.flush()
    return r


def _row(session, job_id):
    return session.execute(text("SELECT task_name, args, lock, queueing_lock, queue_name, status::text, attempts "
                                "FROM procrastinate_jobs WHERE id = :id"), {"id": job_id}).one()


# ---------- enqueue (in the test's rolled-back transaction) ----------

@pytest.mark.parametrize("kind,reel_id", KINDS)
def test_every_kind_round_trips_through_the_view(db_session, kind, reel_id):
    j = jobs.enqueue(db_session, reel_id, kind=kind)
    assert (j.kind, j.reel_id, j.status, j.attempts) == (kind, reel_id, "pending", 0) and j.created_at
    spec = jobs.spec_for(kind, reel_id)
    assert jobs.kind_of(spec.task, spec.kwargs) == (kind, reel_id)
    assert _row(db_session, j.id).task_name == spec.task


def test_unknown_kind_is_rejected(db_session):
    with pytest.raises(ValueError):
        jobs.enqueue(db_session, None, kind="nonsense")


def test_enqueue_is_idempotent_while_waiting(db_session):
    r = _reel(db_session)
    a = jobs.enqueue(db_session, r.id)
    b = jobs.enqueue(db_session, r.id)
    assert a.id == b.id
    assert db_session.scalar(select(func.count()).select_from(Job).where(Job.reel_id == r.id)) == 1
    db_session.execute(text("SELECT 1"))  # the duplicate didn't poison the transaction


def test_item_jobs_carry_per_item_locks(db_session):
    r = _reel(db_session)
    row = _row(db_session, jobs.enqueue(db_session, r.id).id)
    assert (row.lock, row.queueing_lock, row.queue_name) == (f"reel:{r.id}", f"process_reel:{r.id}", "default")
    assert row.args == {"reel_id": r.id}


def test_run_after_delays_and_moves_the_waiting_job(db_session):
    r = _reel(db_session)
    later = datetime.now(timezone.utc) + timedelta(minutes=40)
    j = jobs.enqueue(db_session, r.id, run_after=later)
    assert j.run_after == later
    now = datetime.now(timezone.utc)
    assert jobs.enqueue(db_session, r.id, run_after=now).id == j.id
    db_session.refresh(j)
    assert j.run_after == now


def test_enqueue_while_running_queues_a_second_job(db_session):
    r = _reel(db_session)
    running = jobs.enqueue(db_session, r.id)
    set_job_state(db_session, running.id, "running")
    again = jobs.enqueue(db_session, r.id)
    assert again.id != running.id and again.status == "pending"


def test_conninfo_strips_the_driver():
    assert jobs.conninfo("postgresql+psycopg://u:p@h:1/db") == "postgresql://u:p@h:1/db"


# ---------- with committed data: transactions, the worker, recovery ----------

@pytest.fixture
def committed(engine):
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def clean():
        with factory() as s:
            s.execute(text("DELETE FROM procrastinate_periodic_defers"))
            s.execute(text("DELETE FROM procrastinate_jobs"))
            s.execute(text("DELETE FROM procrastinate_workers"))
            s.execute(delete(Reel))
            s.commit()

    clean()
    yield factory
    clean()


def test_enqueue_in_a_rolled_back_transaction_never_runs(committed):
    with committed() as s:
        rid = _reel(s, "T1").id
        s.commit()
        jobs.enqueue(s, rid)
        s.rollback()
    with committed() as s:
        assert s.scalar(select(func.count()).select_from(Job)) == 0
        jobs.enqueue(s, rid)
        s.commit()
    with committed() as s:
        assert s.scalar(select(Job.status).where(Job.reel_id == rid)) == "pending"


def _work(monkeypatch, handler):
    """Run a worker until the default queue is empty, with `handler(kind, reel_id)` as the job body."""
    import app.tasks  # noqa: F401 — registers the tasks
    from app.pipeline import steps

    monkeypatch.setattr(app.tasks, "_deps", object())
    monkeypatch.setattr(steps, "handle_job", lambda session, job, deps: handler(job.kind, job.reel_id))
    jobs.queue.run_worker(queues=[jobs.DEFAULT_QUEUE], wait=False, install_signal_handlers=False,
                          listen_notify=False, concurrency=1)


def test_worker_runs_each_job_kind(committed, monkeypatch):
    seen = []
    with committed() as s:
        rid = _reel(s, "W1").id
        for kind, reel_id in KINDS:
            jobs.enqueue(s, rid if reel_id else None, kind=kind)
        s.commit()
    _work(monkeypatch, lambda kind, reel_id: seen.append((kind, reel_id)))
    assert sorted(seen, key=str) == sorted([(k, rid if r else None) for k, r in KINDS], key=str)
    with committed() as s:
        assert set(s.scalars(select(Job.status).where(Job.task_name.not_in(("recover_stalled_jobs", "maintenance"))))) == {"done"}  # periodic chores live on other queues


def test_transient_db_errors_retry_then_fail_the_item(committed, monkeypatch):
    calls = []

    def flaky(kind, reel_id):
        calls.append(kind)
        raise sqlalchemy.exc.OperationalError("SELECT 1", {}, Exception("server closed the connection"))

    with committed() as s:
        rid = _reel(s, "R1", status="processing", current_step="fetch").id
        jid = jobs.enqueue(s, rid).id
        s.commit()
    for _ in range(jobs.MAX_ATTEMPTS):
        _work(monkeypatch, flaky)
        with committed() as s:  # skip the backoff wait
            s.execute(text("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE id = :id AND status = 'todo'"),
                      {"id": jid})
            s.commit()
    assert len(calls) == jobs.MAX_ATTEMPTS
    with committed() as s:
        job, reel = s.get(Job, jid), s.get(Reel, rid)
        assert (job.status, job.attempts) == ("failed", jobs.MAX_ATTEMPTS)
        assert reel.status == "failed" and "server closed" not in reel.error  # plain words for the owner …
        assert "server closed" in reel.error_detail  # … the technical detail kept for debugging


def test_other_errors_fail_at_once(committed, monkeypatch):
    calls = []

    def boom(kind, reel_id):
        calls.append(kind)
        raise RuntimeError("kaput")

    with committed() as s:
        jid = jobs.enqueue(s, None, kind="suggest_merges").id
        s.commit()
    _work(monkeypatch, boom)
    with committed() as s:
        assert s.get(Job, jid).status == "failed" and calls == ["suggest_merges"]


def _recover(startup=False) -> int:
    async def go():
        async with jobs.queue.open_async():
            return await jobs.recover_stalled_jobs(jobs.queue, startup=startup)
    return asyncio.run(go())


def _running_job(committed, code, attempts, worker_id=None):
    with committed() as s:
        rid = _reel(s, code, status="processing", current_step="visual").id
        jid = jobs.enqueue(s, rid).id
        set_job_state(s, jid, "running", attempts=attempts, worker_id=worker_id)
        s.commit()
    return rid, jid


def test_job_whose_worker_died_is_retried(committed):
    rid, jid = _running_job(committed, "S1", attempts=0)
    assert _recover() == 1
    with committed() as s:
        job = s.get(Job, jid)
        assert (job.status, job.attempts) == ("pending", 1)


def test_job_crashing_repeatedly_fails_the_item(committed):
    rid, jid = _running_job(committed, "S2", attempts=jobs.MAX_ATTEMPTS - 1)
    _recover()
    with committed() as s:
        reel = s.get(Reel, rid)
        assert s.get(Job, jid).status == "failed"
        assert reel.status == "failed" and reel.error == (
            f"Processing kept stopping while reading its images ({jobs.MAX_ATTEMPTS} tries). Tap Retry, or delete it.")
        assert "visual" in reel.error_detail


def test_live_workers_jobs_are_left_alone(committed):
    with committed() as s:
        wid = s.scalar(text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id"))
        s.commit()
    rid, jid = _running_job(committed, "S3", attempts=0, worker_id=wid)
    assert _recover() == 0
    with committed() as s:
        assert s.get(Job, jid).status == "running"


def test_startup_requeues_interrupted_jobs_without_a_strike(committed):
    with committed() as s:
        wid = s.scalar(text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id"))  # heartbeat is fresh
        s.commit()
    rid, jid = _running_job(committed, "S4", attempts=1, worker_id=wid)
    assert _recover(startup=True) == 1
    with committed() as s:
        job = s.get(Job, jid)
        assert (job.status, job.attempts) == ("pending", 1)


# ---------- periodic chores ----------

def test_periodic_chores_are_registered():
    import app.tasks  # noqa: F401

    periodic = {name: p for (name, _), p in jobs.queue.periodic_registry.periodic_tasks.items()}
    # the stalled-job watchdog is no longer a periodic job behind the item backlog: each worker runs it in-process
    assert set(periodic) == {"maintenance", "cleanup_jobs"}
    assert periodic["maintenance"].cron == "5 * * * *"
    assert jobs.queue.tasks["maintenance"].queue == jobs.MAINTENANCE_QUEUE  # main worker only
    assert jobs.queue.tasks["recover_stalled_jobs"].priority > 0  # a leftover deferred one jumps the queue
    assert periodic["maintenance"].configure_kwargs["queueing_lock"] == "maintenance"  # never piles up


# ---------- fast crash recovery (audit: ~7 min → ~1 min) ----------

def test_dead_worker_is_detected_within_about_a_minute():
    assert jobs.STALLED_AFTER_S <= 60 and jobs.STALLED_AFTER_S >= 4 * jobs.HEARTBEAT_EVERY_S
    assert jobs.WATCHDOG_EVERY_S <= 20


def test_worker_silent_for_a_minute_is_recovered(committed):
    with committed() as s:
        wid = s.scalar(text("INSERT INTO procrastinate_workers (last_heartbeat) VALUES (now() - interval '70 seconds') "
                            "RETURNING id"))
        s.commit()
    rid, jid = _running_job(committed, "F1", attempts=0, worker_id=wid)
    assert _recover() == 1
    with committed() as s:
        assert s.get(Job, jid).status == "pending"


def _reap(data_dir):
    async def go():
        async with jobs.queue.open_async():
            dead = await jobs.reap_dead_workers(jobs.queue, data_dir)
            return dead, await jobs.recover_stalled_jobs(jobs.queue)
    return asyncio.run(go())


def test_restarted_worker_recovers_its_crashed_predecessors_job_at_once(committed, tmp_path):
    import json
    import os
    import socket
    import subprocess

    gone = subprocess.Popen(["true"]); gone.wait()  # a pid that no longer exists
    with committed() as s:
        dead = s.scalar(text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id"))  # heartbeat still fresh
        live = s.scalar(text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id"))
        s.commit()
    jobs.register_worker_process(live, tmp_path)  # this (live) process
    (tmp_path / "workers" / f"{dead}.json").write_text(json.dumps({"pid": gone.pid, "host": socket.gethostname()}))
    _, crashed_job = _running_job(committed, "F2", attempts=0, worker_id=dead)
    _, live_job = _running_job(committed, "F3", attempts=0, worker_id=live)
    pruned, n = _reap(tmp_path)
    assert pruned == [dead] and n == 1
    with committed() as s:
        assert s.get(Job, crashed_job).status == "pending" and s.get(Job, crashed_job).attempts == 1  # a strike
        assert s.get(Job, live_job).status == "running"  # the other worker is untouched
    assert not (tmp_path / "workers" / f"{dead}.json").exists() and (tmp_path / "workers" / f"{live}.json").exists()
    assert json.loads((tmp_path / "workers" / f"{live}.json").read_text())["pid"] == os.getpid()


def test_two_watchdogs_racing_recover_a_job_once(committed):
    rid, jid = _running_job(committed, "F4", attempts=0)

    async def go():
        async with jobs.queue.open_async():
            return await asyncio.gather(jobs.recover_stalled_jobs(jobs.queue), jobs.recover_stalled_jobs(jobs.queue))
    assert sum(asyncio.run(go())) == 1
    with committed() as s:
        assert (s.get(Job, jid).status, s.get(Job, jid).attempts) == ("pending", 1)


def test_procrastinate_version_matches_the_applied_schema():
    """The worker code targets 3.12 (app.worker uses its private Worker API). Upgrading Procrastinate needs a migration
    that runs its new SQL migration files (docs/upgrading.md, "Upgrading Procrastinate"); then bump this."""
    import procrastinate.metadata

    assert procrastinate.metadata.extract_metadata()["version"].startswith("3.12.")
