import gzip
from datetime import date

from app.backup import backup_due, run_backup


class FakeDump:
    def __init__(self): self.calls = 0
    def __call__(self):
        self.calls += 1
        return b"-- dump\nCREATE TABLE reels();\n"


def test_backup_writes_gz_and_rotates(tmp_path):
    d = tmp_path / "backups"; d.mkdir()
    for i in range(16):
        (d / f"reel-2026-11-{i + 1:02d}.sql.gz").write_bytes(b"x")
    path = run_backup(tmp_path, FakeDump(), today=date(2026, 12, 2), keep=14)
    assert path.name == "reel-2026-12-02.sql.gz" and gzip.decompress(path.read_bytes()).startswith(b"-- dump")
    assert len(list(d.glob("reel-*.sql.gz"))) == 14 and path.exists()


def test_backup_due_once_a_day(tmp_path):
    assert backup_due(tmp_path, today=date(2026, 12, 2)) is True
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups" / "reel-2026-12-02.sql.gz").write_bytes(b"x")
    assert backup_due(tmp_path, today=date(2026, 12, 2)) is False
    assert backup_due(tmp_path, today=date(2026, 12, 3)) is True


def test_empty_dump_is_not_kept(tmp_path):
    import pytest
    with pytest.raises(RuntimeError):
        run_backup(tmp_path, lambda: b"", today=date(2026, 12, 2))
    assert not list((tmp_path / "backups").glob("*.gz"))


def test_settings_reports_last_backup(authed, tmp_path):
    from app.config import get_settings
    (get_settings().data_dir / "backups").mkdir(parents=True, exist_ok=True)
    (get_settings().data_dir / "backups" / "reel-2026-12-01.sql.gz").write_bytes(b"x")
    assert authed.get("/api/settings").json()["last_backup"] == "2026-12-01"
