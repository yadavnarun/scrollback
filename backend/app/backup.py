"""Daily database backup: gzip'd pg_dump in data/backups, last 14 kept. Media files live in data/ (Time Machine).

BACKUPS=external (set in the Docker image) turns this off: there the compose `backup` service writes the same files."""
import gzip
import logging
import subprocess
from collections.abc import Callable
from datetime import date
from pathlib import Path

log = logging.getLogger("reel.backup")
COMPOSE = Path(__file__).resolve().parents[2] / "deploy" / "docker-compose.yml"


def docker_pg_dump() -> bytes:
    return subprocess.run(["docker", "compose", "-f", str(COMPOSE), "exec", "-T", "db", "pg_dump", "-U", "reel", "reel"],
                          capture_output=True, check=True, timeout=600).stdout


def _dir(data_dir: Path) -> Path:
    d = Path(data_dir) / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backup_due(data_dir: Path, today: date | None = None) -> bool:
    today = today or date.today()
    return not (Path(data_dir) / "backups" / f"reel-{today.isoformat()}.sql.gz").exists()


def run_backup(data_dir: Path, dump: Callable[[], bytes] = docker_pg_dump, today: date | None = None, keep: int = 14) -> Path:
    today = today or date.today()
    raw = dump()
    if not raw.strip():
        raise RuntimeError("pg_dump produced nothing")
    d = _dir(data_dir)
    out = d / f"reel-{today.isoformat()}.sql.gz"
    tmp = out.with_suffix(".tmp")
    import os

    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(gzip.compress(raw))
    tmp.replace(out)
    for old in sorted(d.glob("reel-*.sql.gz"))[:-keep]:
        old.unlink(missing_ok=True)
    return out


def last_backup(data_dir: Path) -> str | None:
    files = sorted((Path(data_dir) / "backups").glob("reel-*.sql.gz")) if (Path(data_dir) / "backups").exists() else []
    return files[-1].name[5:15] if files else None


def maybe_backup(data_dir: Path) -> None:
    import os

    if os.environ.get("BACKUPS", "").lower() in ("external", "off"):
        return  # Docker: the compose `backup` service writes the same files with the database image's pg_dump
    if backup_due(data_dir):
        try:
            log.info("backup written: %s", run_backup(data_dir))
        except Exception:  # noqa: BLE001
            log.exception("backup failed")
