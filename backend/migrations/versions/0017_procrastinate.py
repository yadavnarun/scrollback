"""job queue moves to Procrastinate: its schema, a `job_queue` compatibility view, and the waiting jobs

1. Procrastinate's own schema (procrastinate_jobs, _workers, _events, _periodic_defers and its SQL functions),
   if it isn't there yet: Procrastinate 3.12.0's schema.sql, vendored in migrations/sql so this migration builds
   the same schema whatever Procrastinate version is installed (it used to read the installed package's file; for
   3.12.x that is the identical text). When upgrading Procrastinate, add a migration that runs each new file from
   procrastinate/sql/migrations with procrastinate.contrib.alembic.migrations_utils.run_procrastinate_sql and sets
   `procrastinate_schema` to the new version (docs/upgrading.md; tests/test_migrations.py enforces it).
2. `job_queue`: a read-only view in the old `jobs` shape (kind strings, reel_id, pending/running/done/failed),
   mapped by app.models.Job, so status checks keep working. Its task -> kind mapping mirrors app.jobs.spec_for.
3. Jobs still waiting (pending) or cut off mid-run (running) in the old `jobs` table are queued in Procrastinate
   (same task/lock/queueing_lock as app.jobs.enqueue would use, run_after kept) and marked 'migrated'. The old
   table is left in place, unused; drop it in a later migration once this has been deployed.

Revision ID: 0017
"""
import json
from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0017"
down_revision = "0016"
procrastinate_schema = "03.12.00"  # the Procrastinate schema version the database has after this migration

SCHEMA_SQL = Path(__file__).resolve().parent.parent / "sql" / "procrastinate_03.12.00_schema.sql"

VIEW = """CREATE OR REPLACE VIEW job_queue AS
SELECT j.id, j.task_name,
       CASE j.task_name
           WHEN 'build_digest' THEN 'digest:' || (j.args->>'week_start')
           WHEN 'analyse_creator' THEN 'creator_analysis:' || (j.args->>'creator_id')
           WHEN 'synthesize_topic' THEN 'synthesize_topic:' || (j.args->>'topic_id')
           WHEN 'build_profile' THEN CASE WHEN (j.args->>'condense')::boolean THEN 'build_profile:condense'
                                          ELSE 'build_profile' END
           ELSE j.task_name
       END AS kind,
       (j.args->>'reel_id')::integer AS reel_id,
       CASE j.status
           WHEN 'todo' THEN 'pending' WHEN 'doing' THEN 'running' WHEN 'aborting' THEN 'running'
           WHEN 'succeeded' THEN 'done' ELSE j.status::text
       END AS status,
       j.attempts,
       j.scheduled_at AS run_after,
       (SELECT min(e.at) FROM procrastinate_events e WHERE e.job_id = j.id) AS created_at
FROM procrastinate_jobs j"""


def _spec(kind: str, reel_id):
    """(task, args, lock, queueing_lock) — a frozen copy of app.jobs.spec_for as of this migration."""
    qlock = kind if reel_id is None else f"{kind}:{reel_id}"
    if kind == "process_reel":
        return ("process_reel", {"reel_id": reel_id}, f"reel:{reel_id}", qlock) if reel_id else None
    name, _, arg = kind.partition(":")
    return {
        "digest": lambda: ("build_digest", {"week_start": arg}, "digest", qlock),
        "creator_analysis": lambda: ("analyse_creator", {"creator_id": int(arg)}, f"creator:{arg}", qlock),
        "synthesize_topic": lambda: ("synthesize_topic", {"topic_id": int(arg)}, f"topic:{arg}", qlock),
        "build_profile": lambda: ("build_profile", {"condense": arg == "condense"}, "profile", qlock),
        "suggest_merges": lambda: ("suggest_merges", {}, "suggest_merges", qlock),
    }.get(name, lambda: None)()


def upgrade() -> None:
    bind = op.get_bind()
    if bind.scalar(text("SELECT to_regclass('procrastinate_jobs')")) is None:
        cur = bind.connection.dbapi_connection.cursor()  # a multi-statement script: run it without parameters
        try:
            cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        finally:
            cur.close()
    op.execute(VIEW)

    if bind.scalar(text("SELECT to_regclass('jobs')")) is None:
        return
    # an interrupted (running) job is due now; duplicates of one item/kind merge, keeping the earliest time
    rows = bind.execute(text("SELECT id, kind, reel_id, CASE WHEN status = 'running' THEN now() ELSE run_after END "
                             "FROM jobs WHERE status IN ('pending', 'running') ORDER BY id")).all()
    for job_id, kind, reel_id, run_after in rows:
        spec = _spec(kind, reel_id)
        if spec is not None:
            task, args, lock, qlock = spec
            bind.execute(text("""INSERT INTO procrastinate_jobs
                                     (queue_name, task_name, lock, queueing_lock, args, scheduled_at)
                                 VALUES ('default', :task, :lock, :qlock, CAST(:args AS jsonb), :at)
                                 ON CONFLICT (queueing_lock) WHERE status = 'todo' DO UPDATE
                                 SET scheduled_at = LEAST(procrastinate_jobs.scheduled_at, EXCLUDED.scheduled_at)"""),
                         {"task": task, "lock": lock, "qlock": qlock, "args": json.dumps(args), "at": run_after})
        bind.execute(text("UPDATE jobs SET status = 'migrated', locked_at = NULL WHERE id = :id"), {"id": job_id})


def downgrade() -> None:
    # The queue now lives in procrastinate_jobs; going back would mean copying it into the old `jobs` table, which
    # nothing does.
    raise NotImplementedError("0017 is irreversible (the job queue moved to Procrastinate). Scrollback migrations "
                              "are forward-only; restore a backup instead (docs/upgrading.md).")
