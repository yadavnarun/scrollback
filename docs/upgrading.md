# Upgrading Scrollback

Releases are tagged `vX.Y.Z` on GitHub, and each lists its changes in `CHANGELOG.md` (written by the release
automation). Upgrading means getting the new code, rebuilding the web app, and restarting. The restart applies any
database migrations by itself.

## Before you upgrade: take a backup

Scrollback already backs the database up once a day to `data/backups/reel-YYYY-MM-DD.sql.gz` (14 days are kept).
Take a fresh one right before upgrading, so nothing saved since this morning is at risk:

```bash
mkdir -p data/backups
docker compose -f deploy/docker-compose.yml exec -T db pg_dump -U reel reel \
  | gzip > "data/backups/pre-upgrade-$(date +%F-%H%M).sql.gz"
ls -lh data/backups/ | tail -3      # check the file isn't tiny
```

`pre-upgrade-*` files aren't removed by the daily rotation. Delete them yourself once you're happy with the upgrade.
Media (videos, frames, thumbnails) lives in `data/reels/` and isn't touched by migrations. Time Machine covers it.

## Upgrade

```bash
git fetch --tags
git checkout vX.Y.Z                      # or: git pull, to follow main
(cd frontend && npm ci && npm run build) # run.sh only builds the web app when it's missing
deploy/scrollback restart                # or Ctrl-C and re-run ./deploy/run.sh
deploy/scrollback status
```

On restart, `deploy/run.sh`:

1. starts Postgres and waits for it,
2. runs `uv sync`, which installs the new Python dependencies,
3. runs `uv run alembic upgrade head`, which applies the new migrations in order (each one in a transaction),
4. requeues any job that was running when the app stopped, then starts the workers and the API.

Upgrading never changes the search models your library was embedded with: an install keeps the embedding model and
reranker it started with, even when a release changes the defaults ([configuration.md](configuration.md#search-models)).

If a migration fails, `run.sh` stops before starting the app, and the database stays at the last revision that
succeeded. Read the error in `deploy/scrollback logs`. The fix is usually a code update. If it isn't, roll back (below).

Check which revision the database is at:

```bash
cd backend && uv run alembic current     # e.g. "0023 (head)"; "(head)" means it's up to date
```

## Rolling back

**Migrations are forward-only.** Some of them can't be undone without losing data. Examples: 0011 replaced the
embeddings, 0017 moved the job queue to Procrastinate, 0018 dropped the old `jobs` table, and 0021 (members and
shared vaults) gave notes, Recall cards, profiles and digests an owner. Their `downgrade()`
raises `NotImplementedError` instead of guessing. The ones that can be undone without loss (for example 0019 and 0020)
have real downgrades, but don't rely on that in production. To go back to an older version, restore the backup you
took before upgrading:

```bash
deploy/scrollback stop
git checkout vOLD.VERSION
(cd frontend && npm ci && npm run build)
docker compose -f deploy/docker-compose.yml up -d db
docker compose -f deploy/docker-compose.yml exec -T db dropdb -U reel --force reel
docker compose -f deploy/docker-compose.yml exec -T db createdb -U reel reel
gunzip -c data/backups/pre-upgrade-YYYY-MM-DD-HHMM.sql.gz \
  | docker compose -f deploy/docker-compose.yml exec -T db psql -q -U reel reel
deploy/scrollback start
```

Anything saved after the backup is lost from the database. Its media files stay in `data/reels/`, unused.

## For maintainers

### How migrations are kept honest

- `backend/migrations/versions/0001_initial.py` is the v1 schema written out as plain SQL. It never imports
  `app.models`, so later model changes can't change what a fresh install gets. Every later change is a new, numbered,
  idempotent migration (`IF NOT EXISTS` and guarded `DO` blocks).
- `tests/test_migrations.py` runs in CI and checks that:
  - `alembic check` finds nothing to autogenerate (models and migrations agree);
  - an empty database migrated to head has the same catalog-level schema as a database built from `app.models`, as a
    v0.1.0 install (made by the old `create_all`-style 0001) upgraded to head, and as a database taken down to base
    and back up one revision at a time;
  - irreversible migrations refuse to downgrade, and no `downgrade()` is a silent no-op;
  - the database's Procrastinate schema is exactly what the installed Procrastinate's `schema.sql` makes.

### Upgrading Procrastinate

The job queue's tables and SQL functions belong to Procrastinate, and each Procrastinate release can change them.
Migration 0017 applied **Procrastinate 3.12.0's** schema, vendored in `backend/migrations/sql/` so it never changes.
`pyproject.toml` pins `procrastinate>=3.12.0,<3.13`. To move to a new minor version:

1. Bump the pin in `backend/pyproject.toml` and run `uv lock`.
2. Run `uv run pytest -q tests/test_migrations.py`.
   `test_migrations_cover_the_installed_procrastinate_schema` lists the package's new SQL migration files
   (`procrastinate/sql/migrations/03.13.00_*.sql`, …).
3. Add a migration that runs them in order, and set `procrastinate_schema` to the new version:

   ```python
   from procrastinate.contrib.alembic.migrations_utils import irreversible, run_procrastinate_sql

   revision = "0042"
   down_revision = "0041"
   procrastinate_schema = "03.13.00"

   FILES = ["03.13.00_01_pre_something.sql", "03.13.00_50_post_something.sql"]


   def upgrade() -> None:
       for name in FILES:
           run_procrastinate_sql(name)


   def downgrade() -> None:
       irreversible()
   ```

   Procrastinate splits its files into `pre` (run before new code is deployed) and `post` (run after) to allow
   zero-downtime deploys. Scrollback restarts everything at once, and `run.sh` migrates before any new worker
   starts, so running both in one migration is fine.
4. Update `test_procrastinate_version_matches_the_applied_schema` in `tests/test_jobs.py`.
5. Run the full suite. `test_procrastinate_schema_matches_the_installed_package` then checks that the 3.12.0 schema
   plus your migration gives exactly the new `schema.sql`.

Patch releases (3.12.x) that ship no SQL migration files need only the `uv lock` and a test run.
