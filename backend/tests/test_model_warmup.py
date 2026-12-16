"""Model warm-up (app.model_warmup): what gets downloaded for the config, real on-disk progress, retries, and the status
the API serves. Every model here is fake: nothing is downloaded and no network is used."""
import json
import os
import threading
import time
from pathlib import Path

import pytest

from app import model_warmup as mw
from app.config import Settings


def settings(tmp_path, **kw) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", model_cache_dir=tmp_path / "models", **kw)


def fake(key, tmp_path, size, write=None, fail=0, repo=None):
    """A model whose 'download' writes `write` bytes (default: size) into its folder; fails the first `fail` times."""
    folder = tmp_path / "cache" / key
    calls = []

    def prepare():
        calls.append(1)
        if len(calls) <= fail:
            raise OSError("network unreachable")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "weights.bin").write_bytes(b"x" * (size if write is None else write))
    spec = mw.ModelSpec(key, key.title(), size, [folder], prepare, repo=repo)
    spec.calls = calls
    return spec


# ---------- what the config needs ----------

def test_plan_follows_the_enabled_steps(tmp_path, monkeypatch):
    full = settings(tmp_path, pipeline={"steps": {"transcribe": {"separate_vocals": "on"}}})
    keys = [m.key for m in mw.plan(full)]
    assert keys == ["easyocr", "demucs", "whisper", "embedder", "reranker"]  # the order a save needs them
    plan = {m.key: m for m in mw.plan(full)}
    assert plan["embedder"].exact and 0.5 * mw.GB < plan["embedder"].size < mw.GB  # fastembed's size for e5-large-int8
    assert plan["whisper"].repo and "whisper" in plan["whisper"].repo
    assert 2 * mw.GB < sum(m.size for m in plan.values()) < 4 * mw.GB  # "about 3 GB" in the docs

    lean = settings(tmp_path, pipeline={"steps": {"visual": {"enabled": False},
                                                  "transcribe": {"engine": "api", "separate_vocals": False}}})
    assert [m.key for m in mw.plan(lean)] == ["embedder", "reranker"]

    # separate_vocals: auto (the default) separates only on an NVIDIA GPU, so Demucs is downloaded only there
    import app.pipeline.devices as devices
    monkeypatch.setattr(devices, "torch_device", lambda d=None: "cpu")
    assert "demucs" not in [m.key for m in mw.plan(settings(tmp_path))]
    monkeypatch.setattr(devices, "torch_device", lambda d=None: "cuda")
    assert "demucs" in [m.key for m in mw.plan(settings(tmp_path))]


def test_plan_does_not_download_anything(tmp_path, monkeypatch):
    import huggingface_hub

    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda *a, **k: pytest.fail("downloaded while planning"))
    mw.plan(settings(tmp_path))
    assert not (tmp_path / "models").exists() or not any((tmp_path / "models").iterdir())


# ---------- progress ----------

def test_disk_bytes_counts_files_once(tmp_path):
    (tmp_path / "blobs").mkdir()
    (tmp_path / "blobs" / "abc").write_bytes(b"x" * 100)
    (tmp_path / "snap").mkdir()
    (tmp_path / "snap" / "model.bin").symlink_to(tmp_path / "blobs" / "abc")
    (tmp_path / "single.th").write_bytes(b"y" * 7)
    assert mw.disk_bytes([tmp_path / "blobs", tmp_path / "snap"]) == 100
    assert mw.disk_bytes([tmp_path / "single.th", tmp_path / "missing"]) == 7
    # newer huggingface_hub: the repo folder only links into a `blobs` folder shared by the whole cache
    (tmp_path / "models--org--repo" / "snapshots" / "abc").mkdir(parents=True)
    (tmp_path / "models--org--repo" / "snapshots" / "abc" / "model.onnx").symlink_to(tmp_path / "blobs" / "abc")
    (tmp_path / "models--org--repo" / "snapshots" / "abc" / "copy.onnx").symlink_to(tmp_path / "blobs" / "abc")
    assert mw.disk_bytes([tmp_path / "models--org--repo"]) == 100


def test_warm_up_downloads_everything_and_reports_ready(tmp_path):
    specs = [fake("whisper", tmp_path, 300, repo="org/whisper"), fake("embedder", tmp_path, 500)]
    sizes = []
    final = mw.warm_up(specs, tmp_path, refine=lambda repo, pat: sizes.append(repo) or 400)
    assert sizes == ["org/whisper"]  # the Hugging Face file list replaces the estimate
    assert final["state"] == "ready" and final["done_bytes"] == final["total_bytes"] == 800  # actual bytes on disk
    status = mw.read_status(tmp_path)
    assert status["state"] == "ready" and [m["state"] for m in status["models"]] == ["ready", "ready"]


def test_eta_comes_from_the_measured_rate(tmp_path):
    folder = tmp_path / "embedder"
    specs = [mw.ModelSpec("whisper", "Speech recognition", 100, [tmp_path / "none"], lambda: None, state="ready"),
             mw.ModelSpec("embedder", "Search by meaning", 500, [folder], lambda: None, state="downloading")]
    clock = iter(range(0, 10_000, 5))
    progress = mw.Progress(specs, tmp_path / mw.STATUS_FILE, clock=lambda: float(next(clock)))
    progress.state = "downloading"
    folder.mkdir()
    (folder / "a.incomplete").write_bytes(b"x" * 100)
    first = progress.snapshot()
    (folder / "a.incomplete").write_bytes(b"x" * 300)
    second = progress.snapshot()
    # a ready model counts whole (its own size when nothing is on disk where we look)
    assert (first["done_bytes"], first["total_bytes"], first["current"]) == (200, 600, "Search by meaning")
    assert first["eta_s"] is None  # one sample: no rate yet
    assert second["done_bytes"] == 400 and second["eta_s"] == 10  # 200 bytes in 10 s, 200 left


def test_progress_is_written_while_a_model_downloads(tmp_path, monkeypatch):
    """Halfway through the second model, the status file already says so (bytes on disk, whoever downloads)."""
    monkeypatch.setattr(mw, "POLL_S", 0.05)
    folder, seen = tmp_path / "cache" / "embedder", {}

    def slow():
        folder.mkdir(parents=True)
        (folder / "part.incomplete").write_bytes(b"x" * 250)
        time.sleep(0.4)
        seen["status"] = mw.read_status(tmp_path)
        (folder / "part.incomplete").write_bytes(b"x" * 500)
    specs = [fake("whisper", tmp_path, 100), mw.ModelSpec("embedder", "Search by meaning", 500, [folder], slow)]
    assert mw.warm_up(specs, tmp_path, refine=None)["state"] == "ready"
    st = seen["status"]
    assert st["state"] == "downloading" and st["current"] == "Search by meaning"
    assert (st["done_bytes"], st["total_bytes"]) == (350, 600)


def test_a_failed_download_is_retried_then_reported(tmp_path):
    waits = []
    flaky = fake("whisper", tmp_path, 100, fail=1)
    final = mw.warm_up([flaky, fake("embedder", tmp_path, 50)], tmp_path, refine=None, sleep=waits.append)
    assert final["state"] == "ready" and waits == [mw.RETRY_AFTER_S[0]] and len(flaky.calls) == 2

    broken = fake("reranker", tmp_path, 10, fail=99)
    final = mw.warm_up([broken], tmp_path, refine=None, sleep=waits.append)
    assert final["state"] == "failed" and len(broken.calls) == 1 + len(mw.RETRY_AFTER_S)
    assert "network unreachable" in final["models"][0]["error"]


def test_a_model_already_on_disk_is_not_loaded_again(tmp_path):
    """EasyOCR and Demucs have no download-only call: after the first run their files are there, so no reload."""
    spec = fake("easyocr", tmp_path, 100)
    spec.skip_if_present = True
    spec.prepare()
    assert mw.warm_up([spec], tmp_path, refine=None)["state"] == "ready" and len(spec.calls) == 1


def test_a_stale_download_reads_as_paused(tmp_path):
    assert mw.read_status(tmp_path) is None
    mw.write_status(tmp_path / mw.STATUS_FILE, {"state": "downloading", "total_bytes": 10, "done_bytes": 4,
                                                "eta_s": 30, "updated_at": time.time() - 3600, "models": []})
    s = mw.read_status(tmp_path)
    assert s["state"] == "paused" and s["eta_s"] is None and s["done_bytes"] == 4
    (tmp_path / mw.STATUS_FILE).write_text("{not json")
    assert mw.read_status(tmp_path) is None


def test_only_one_warm_up_runs_at_a_time(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def plan(s):
        started.set()
        release.wait(5)
        return []
    monkeypatch.setattr(mw, "plan", plan)
    s = settings(tmp_path)
    first = mw.start(s)
    assert first is not None and started.wait(5)
    assert mw.start(s) is None  # the lock file is held
    release.set()
    first.join(5)
    assert mw.read_status(s.data_dir)["state"] == "ready"


def test_model_lock_makes_a_second_loader_wait(tmp_path):
    order = []
    with mw.model_lock("easyocr", tmp_path):
        t = threading.Thread(target=lambda: (mw.model_lock("easyocr", tmp_path).__enter__(), order.append("job")))
        t.start()
        time.sleep(0.2)
        order.append("warm-up done")
    t.join(5)
    assert order == ["warm-up done", "job"]


# ---------- the API ----------

def test_stats_reports_the_model_download(authed):
    from app.config import get_settings

    data = Path(get_settings().data_dir)
    (data / mw.STATUS_FILE).unlink(missing_ok=True)
    assert authed.get("/api/stats").json()["models"] is None
    mw.write_status(data / mw.STATUS_FILE, {
        "state": "downloading", "total_bytes": 6 * mw.GB, "done_bytes": 2 * mw.GB, "eta_s": 360,
        "current": "Speech recognition", "updated_at": time.time(),
        "models": [{"key": "whisper", "label": "Speech recognition", "state": "downloading", "size": 1, "done": 0}]})
    try:
        m = authed.get("/api/stats").json()["models"]
        assert (m["state"], m["done_bytes"], m["eta_s"], m["current"]) == ("downloading", 2 * mw.GB, 360,
                                                                          "Speech recognition")
    finally:
        os.remove(data / mw.STATUS_FILE)


def test_worker_status_file_is_plain_json(tmp_path):
    mw.warm_up([fake("embedder", tmp_path, 5)], tmp_path, refine=None)
    data = json.loads((tmp_path / mw.STATUS_FILE).read_text())
    assert data["state"] == "ready" and data["finished_at"]
