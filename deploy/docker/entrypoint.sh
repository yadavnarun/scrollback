#!/bin/sh
# Scrollback container entrypoint.
#
#   api         the web app and API (uvicorn) on $PORT (8000)
#   worker      REEL_WORKERS pipeline workers (default 1), each restarted if it crashes
#   migrate     apply database migrations (alembic upgrade head) under a Postgres advisory lock, then exit
#   seed-demo   fill an EMPTY database with the fictional demo library
#   token       print the access code
#   <anything>  run it (e.g. `python -m app.config show`)
#
# Started as root (the default), it makes sure the data / models / config folders are writable, optionally switches
# the `app` user to PUID / PGID (to match the owner of bind-mounted folders), then drops to `app`.
set -eu

: "${DATA_DIR:=/data}"
: "${MODELS_DIR:=/models}"
: "${SCROLLBACK_CONFIG:=/config/scrollback.yaml}"
export DATA_DIR MODELS_DIR SCROLLBACK_CONFIG

if [ "$(id -u)" = 0 ]; then
  if [ -n "${PGID:-}" ] && [ "$PGID" != "$(id -g app)" ]; then groupmod -o -g "$PGID" app; usermod -g "$PGID" app; fi
  if [ -n "${PUID:-}" ] && [ "$PUID" != "$(id -u app)" ]; then usermod -o -u "$PUID" app; fi
  for d in "$DATA_DIR" "$MODELS_DIR" "$(dirname "$SCROLLBACK_CONFIG")"; do
    mkdir -p "$d"
    # A folder Docker created for a bind mount belongs to root: hand it to the app (top level only).
    if [ "$(stat -c %u "$d")" = 0 ]; then chown app:app "$d"; fi
  done
  exec setpriv --reuid=app --regid=app --init-groups "$0" "$@"
fi

SECRETS="$DATA_DIR/secrets.env"

load_secrets() {
  # APP_TOKEN / SESSION_SECRET from the environment (.env), else generated once into $DATA_DIR/secrets.env.
  if [ -z "${APP_TOKEN:-}" ] || [ -z "${SESSION_SECRET:-}" ]; then
    if [ ! -s "$SECRETS" ]; then
      (umask 077 && python -c 'import secrets
print("APP_TOKEN=" + secrets.token_urlsafe(12))
print("SESSION_SECRET=" + secrets.token_urlsafe(32))' > "$SECRETS.tmp" && mv "$SECRETS.tmp" "$SECRETS")
      echo "Created your access code: $(sed -n 's/^APP_TOKEN=//p' "$SECRETS")  (kept in $SECRETS; set APP_TOKEN in .env to choose your own)"
    fi
    if [ -z "${APP_TOKEN:-}" ]; then APP_TOKEN="$(sed -n 's/^APP_TOKEN=//p' "$SECRETS")"; fi
    if [ -z "${SESSION_SECRET:-}" ]; then SESSION_SECRET="$(sed -n 's/^SESSION_SECRET=//p' "$SECRETS")"; fi
    export APP_TOKEN SESSION_SECRET
  fi
}

cmd="${1:-api}"
case "$cmd" in
  api)
    load_secrets
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers \
      --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1,172.16.0.0/12}" ;;
  worker)
    # Nothing is processing yet in this container, so any job still marked running was cut off by the last stop:
    # requeue it now (as deploy/run.sh does). Scale with REEL_WORKERS, not `docker compose up --scale worker=N`:
    # this start-up recovery assumes no other worker container is running.
    if [ "${RECOVER_ON_START:-1}" = 1 ]; then python -m app.worker --recover || true; fi
    n="${REEL_WORKERS:-1}"
    trap 'trap - TERM INT; kill 0; exit 0' TERM INT
    i=1
    while [ "$i" -le "$n" ]; do
      role=main; if [ "$i" -gt 1 ]; then role=helper; fi
      (
        while true; do
          REEL_WORKER_ROLE=$role python -m app.worker || echo "worker $i exited with $? — restarting in 5s" >&2
          sleep 5
        done
      ) &
      i=$((i + 1))
    done
    wait ;;
  migrate)
    exec python - <<'PY'
import time

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import get_settings

LOCK = 0x5C801BAC  # one migration at a time, whoever runs it
engine = create_engine(get_settings().database_url)
for attempt in range(60):
    try:
        conn = engine.connect()
        break
    except Exception as e:  # noqa: BLE001 — the database may still be starting
        if attempt == 59:
            raise
        print(f"waiting for the database: {e.__class__.__name__}", flush=True)
        time.sleep(2)
conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": LOCK})
try:
    command.upgrade(Config("alembic.ini"), "head")
    print("database is up to date", flush=True)
finally:
    conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK})
    conn.close()
PY
    ;;
  seed-demo)
    exec python scripts/seed_demo.py ;;
  token)
    load_secrets >/dev/null
    echo "$APP_TOKEN" ;;
  *)
    exec "$@" ;;
esac
