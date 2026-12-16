"""The deploy shell scripts run under `set -euo pipefail`: reading an optional value from backend/.env must not end
the script when the file (or the line) isn't there yet."""
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_scrollback_cli_runs_before_backend_env_exists(tmp_path):
    (tmp_path / "deploy").mkdir()
    (tmp_path / "backend").mkdir()  # a fresh clone: no backend/.env yet
    script = tmp_path / "deploy" / "scrollback"
    shutil.copy(DEPLOY / "scrollback", script)
    r = subprocess.run(["bash", str(script), "help"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "deploy/scrollback install" in r.stdout


@pytest.mark.parametrize("name", ["scrollback", "create-tunnel.sh", "run.sh"])
def test_app_port_read_tolerates_a_missing_line(name):
    """Every `grep … | cut` over backend/.env is followed by `|| true` (pipefail turns a no-match into an exit)."""
    for line in (DEPLOY / name).read_text().splitlines():
        if "grep -E '^" in line and "$(" in line:
            assert "|| true)" in line, f"{name}: {line.strip()}"
