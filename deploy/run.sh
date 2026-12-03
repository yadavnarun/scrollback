#!/usr/bin/env bash
# Start Scrollback on this Mac: Postgres (Docker) + API + worker. Ctrl-C stops the API and worker.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

ENV_FILE="$ROOT/backend/.env"
if [ ! -f "$ENV_FILE" ]; then
  TOKEN="$(python3 -c 'import secrets;print(secrets.token_urlsafe(12))')"
  cat > "$ENV_FILE" <<EOT
DATABASE_URL=postgresql+psycopg://reel:reel@localhost:5434/reel
DATA_DIR=$ROOT/data
APP_TOKEN=$TOKEN
SESSION_SECRET=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')
COOKIE_SECURE=true
APP_PORT=47613
CLAUDE_MODEL_PIPELINE=sonnet
CLAUDE_MODEL_ASK=sonnet
CLAUDE_MODEL_FAST=haiku
# Reddit needs a free "script" app from https://www.reddit.com/prefs/apps
REDDIT_CLIENT_ID=
REDDIT_CLIENT_SECRET=
EOT
  chmod 600 "$ENV_FILE"
  echo "Created backend/.env — your access code is: $TOKEN"
fi
mkdir -p "$ROOT/data"
APP_PORT="$(grep -E '^APP_PORT=' "$ENV_FILE" | cut -d= -f2)"
APP_PORT="${APP_PORT:-47613}"

if ! docker info >/dev/null 2>&1; then
  echo "Starting Docker Desktop…"; open -a Docker
  until docker info >/dev/null 2>&1; do sleep 2; done
fi
docker compose -f deploy/docker-compose.yml up -d db
until docker compose -f deploy/docker-compose.yml exec -T db pg_isready -U reel >/dev/null 2>&1; do sleep 1; done

if [ ! -f frontend/dist/index.html ] || [ "${REBUILD:-0}" = "1" ]; then
  (cd frontend && { [ -s "$HOME/.nvm/nvm.sh" ] && . "$HOME/.nvm/nvm.sh" || true; } && npm ci --silent && npm run build --silent)
fi

cd backend
uv sync --quiet
uv run alembic upgrade head
# Nothing is processing yet, so any job still marked running was interrupted by the last stop: requeue it now
# (without counting it as a crash). While running, workers recover each other's jobs if one dies (app.jobs).
uv run python -m app.worker --recover
# Keep the database up. Docker Desktop can quit, or hang with its VM dead (commands block forever), so every
# check has a time limit; three failed minutes in a row while Docker's processes are still around = hung → restart it.
limit() { perl -e 'alarm shift; exec @ARGV' "$@"; }   # macOS has no `timeout`
docker_ok() { limit 15 docker info >/dev/null 2>&1; }
db_ok() { limit 15 docker compose -f "$ROOT/deploy/docker-compose.yml" exec -T db pg_isready -U reel >/dev/null 2>&1; }
( set +e; fails=0
  while sleep 60; do
    if docker_ok && db_ok; then fails=0; continue; fi
    fails=$((fails + 1))
    if ! docker_ok; then
      if pgrep -qf com.docker.backend && [ "$fails" -ge 3 ]; then
        echo "$(date '+%F %T') watchdog: Docker is not responding — restarting Docker Desktop" >&2
        osascript -e 'quit app "Docker Desktop"' >/dev/null 2>&1; sleep 20
        pkill -9 -f com.docker.backend; pkill -9 -f "Docker Desktop.app"; sleep 3
      fi
      if ! pgrep -qf com.docker.backend; then
        echo "$(date '+%F %T') watchdog: Docker is not running — starting Docker Desktop" >&2
        open -a Docker
      fi
      for _ in $(seq 1 60); do docker_ok && break; sleep 3; done
    fi
    if docker_ok && ! db_ok; then
      echo "$(date '+%F %T') watchdog: database not ready — starting it" >&2
      limit 120 docker compose -f "$ROOT/deploy/docker-compose.yml" up -d db >&2
    fi
    docker_ok && db_ok && fails=0
  done ) &
# Workers (Procrastinate, one job at a time each, models loaded per process) process saved items; each is restarted
# if it crashes (e.g. an ML library dies). A restarted worker first re-queues the job its crashed predecessor was
# running (it finds workers from this Mac whose process is gone — safe while the other workers keep running, unlike
# --recover, which assumes no worker is running); every worker also checks for dead workers every 15 s, so an
# interrupted save is picked up again within about a minute. Worker 1 also takes the hourly-chores queue; extra
# workers (REEL_WORKERS, default 2) only process items so bursts of shares clear faster.
WORKERS="$(grep -E '^REEL_WORKERS=' "$ENV_FILE" | cut -d= -f2 || true)"; WORKERS="${WORKERS:-2}"
for n in $(seq 1 "$WORKERS"); do
  role=main; [ "$n" -gt 1 ] && role=helper
  ( set +e; while true; do REEL_WORKER_ROLE=$role uv run python -m app.worker; echo "worker $n exited with $? — restarting in 5s" >&2; sleep 5; done ) &
done
# Cloudflare tunnel for this app only (created by deploy/create-tunnel.sh); your other tunnels are untouched.
TUNNEL_CFG="$ROOT/deploy/cloudflared.yml"
if [ -f "$TUNNEL_CFG" ]; then
  ( set +e; while true; do cloudflared tunnel --no-autoupdate --config "$TUNNEL_CFG" run; echo "tunnel exited — restarting in 5s" >&2; sleep 5; done ) &
fi
trap 'kill 0' EXIT
echo "Scrollback: http://localhost:$APP_PORT"
uv run uvicorn app.main:app --host 127.0.0.1 --port "$APP_PORT" --proxy-headers
