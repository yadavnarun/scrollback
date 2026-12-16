# Contributing to Scrollback

Thanks for helping. Scrollback is a self-hosted app with three parts: a FastAPI backend and worker (`backend/`), a
React PWA (`frontend/`), and a WXT browser extension (`extension/`). They share one version number.

## Dev setup

You need a Mac or Linux machine with Docker, [uv](https://docs.astral.sh/uv/), Node 20+ and ffmpeg. An Apple
Silicon Mac runs the pipeline on its GPU (MLX Whisper); on Linux it runs on the CPU (or an NVIDIA GPU) with
faster-whisper.

```bash
docker compose -f docker-compose.dev.yml up -d db   # Postgres 17 + pgvector on :5433 (dev and tests)
(cd backend && uv sync)                             # on Linux: uv sync --extra cpu (CPU-only PyTorch)
(cd frontend && npm ci)
(cd extension && npm ci)
```

To run the app with demo data, follow [Try it with demo data](README.md#try-it-with-demo-data). The frontend dev
server (`npm run dev`) proxies `/api` to `:47613`.

## Tests

```bash
(cd backend && uv run pytest -q -m "not slow")   # 500+ tests against real Postgres on :5433 (database reel_test)
(cd frontend && npm test && npm run build)
(cd extension && npm test && npm run build && npm run build:firefox)
```

- Tests marked `slow` download models and run real ML. CI skips them; run them before changing the pipeline.
- To use another database, set `DATABASE_URL=postgresql+psycopg://reel:reel@localhost:5433/<name>`. The suite
  rebuilds that database's `public` schema from migrations, and the migration tests create and drop scratch
  databases named `reel_mig_*` on the same server. Never point the suite at a database you care about.
- AI quality evals live in `backend/evals/` ([docs/evals.md](docs/evals.md)).

CI (`.github/workflows/ci.yml`) runs all of the above on every pull request.

## Commit messages: Conventional Commits

Releases and `CHANGELOG.md` are generated from commit messages by
[release-please](https://github.com/googleapis/release-please), so commits on `main` (or squash-merge titles) must
follow [Conventional Commits](https://www.conventionalcommits.org):

```
feat(ask): cite the exact moment in a video
fix(worker): requeue jobs whose worker died mid-download
docs: explain the Cloudflare tunnel setup
feat!: drop the legacy CLAUDE_MODEL_* settings     ← "!" (or a BREAKING CHANGE: footer) marks a breaking change
```

| Type | Goes into | Version bump (before 1.0) |
|---|---|---|
| `feat` | Features | minor |
| `fix`, `perf`, `revert`, `docs`, `deps` | Bug Fixes / Performance / … | patch |
| `refactor`, `test`, `build`, `ci`, `chore`, `style` | not listed | none on their own |
| any type with `!` / `BREAKING CHANGE:` | Breaking changes | minor (major after 1.0) |

Scopes are optional; use the area you touched (`ask`, `recall`, `worker`, `extension`, `migrations`…).

### How releases happen

On every push to `main`, release-please updates a `chore: release X.Y.Z` pull request. It bumps `version.txt`,
`backend/pyproject.toml`, `frontend/package.json` and `extension/package.json` (the extension manifest reads its
version from there), updates the lockfiles and `CHANGELOG.md` (created by the first release). Merging that pull
request tags `vX.Y.Z`, publishes the GitHub release, attaches the Chrome/Edge and Firefox extension zips, and
publishes the Docker images to `ghcr.io/yadavnarun/scrollback` (`.github/workflows/release.yml`). Don't edit version
numbers by hand.

## Database migrations

The schema lives in `backend/app/models.py` (SQLAlchemy 2) and `backend/migrations/versions/` (Alembic). Both have
to describe the same schema, and CI checks that they do.

**Writing one**

1. Change `app/models.py`.
2. Add `backend/migrations/versions/NNNN_short_name.py`: the next number, with `down_revision` set to the current
   head. You can start from `uv run alembic revision -m "..."` or `uv run alembic revision --autogenerate -m "..."`
   against a database at head, then rewrite the operations as **idempotent SQL**, the house style:
   `ADD COLUMN IF NOT EXISTS`, `CREATE TABLE/INDEX IF NOT EXISTS`, and `DO $$ … $$` blocks guarded by catalog checks
   for anything else. A migration must work on every install, however that install reached the previous revision.
3. Write a `downgrade()` that undoes the upgrade when it can be done without losing data. Otherwise raise
   `NotImplementedError` with a pointer to `docs/upgrading.md`. Migrations are forward-only in production
   ([docs/upgrading.md](docs/upgrading.md#rolling-back)), but `downgrade()` is never a silent `pass`.
4. Never import `app.models` (or other app code that can change) in a migration. Freeze whatever it needs as a copy,
   the way 0017 freezes `app.jobs.spec_for` and Procrastinate's schema.
5. Never edit a migration that has been released. Existing installs won't run it again, so the edit would only reach
   fresh installs and their schemas would drift apart. Add a new migration instead.
6. Data migrations (`UPDATE …`) are fine, but keep them restartable and fast. They run during `deploy/scrollback
   restart`, while the app is down.

**Checking one**: `uv run pytest -q tests/test_migrations.py` (CI runs it as its own step). It checks that:

- `alembic check` finds no difference between the models and the migrated database. Its filters live in
  `migrations/env.py`: Procrastinate's tables and the `job_queue` view are left out, while types (including pgvector
  dimensions) and server defaults are compared. When you add an index, constraint or server default in a migration,
  declare it in the model too.
- a fresh install, a database built from the models, a v0.1.0 install upgraded to head, and a stepwise
  base→head upgrade all produce the same schema. The comparison reads columns, defaults, constraints, indexes,
  views, functions, triggers and sequences from the Postgres catalogs.
- downgrades behave, and Procrastinate's schema matches the installed package. To upgrade Procrastinate, see
  [docs/upgrading.md](docs/upgrading.md#upgrading-procrastinate).

You can also run `alembic check` against a database at head: `DATABASE_URL=... uv run alembic check`.

## Adding an AI provider or a source

Both are plugins registered through Python entry points, so they can live in their own package:

- **AI provider** (`scrollback.providers`): [docs/providers.md](docs/providers.md#writing-a-provider-plugin)
- **Source**, a new kind of link Scrollback can save and download (`scrollback.sources`):
  [docs/extending.md](docs/extending.md)

If you're adding a built-in one instead, put it next to the existing ones, register it the same way, and add tests
with recorded fixtures (`backend/tests/fixtures/`). Tests must not reach the network.

## Pull requests

- Keep each one focused, and include tests for behaviour changes.
- Run the suites above. Run the slow ones too if you touched the pipeline.
- UI changes: add a screenshot, and check keyboard use and both colour schemes.
- Security issues: see [SECURITY.md](SECURITY.md). Don't open a public issue for them.

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
