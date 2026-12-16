"""Model warm-up: when a worker starts, download the local models the enabled pipeline steps need, in the background,
and record the progress where the API (and so the app) can read it.

A fresh install has none of them (~3 GB with the defaults: Whisper, Demucs, EasyOCR, the embedding model and the
search reranker). Without this the first save downloaded them one step at a time, silently, for 10-20 minutes.

- `plan(settings)` lists what the current config needs, each with its expected size (the library's own metadata where
  it has one — fastembed's model list, the Hugging Face file list — else a measured figure) and the folders its files
  land in.
- `warm_up()` prepares them in pipeline order with each library's own download call (download only where the library
  has one; EasyOCR and Demucs have none, so they load once and are dropped). Nothing waits for it: a save that needs a
  model meanwhile triggers the same download and waits on the library's file locks (Hugging Face) or `model_lock`.
- Progress is the bytes on disk in each model's folders — real progress, whoever is downloading — polled every couple of
  seconds and written atomically to DATA_DIR/models.json. Workers and the API may be separate containers sharing the
  data volume; `read_status()` is what the API serves under /api/stats.

Only one warm-up runs at a time across processes (a lock file next to the status file); a crashed worker's lock is
released by the OS, and its restart resumes the downloads where they stopped.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("reel.models")

STATUS_FILE = "models.json"
LOCK_FILE = "models.lock"
POLL_S = 2.0
STALE_AFTER_S = 90          # a "downloading" status older than this: the warm-up isn't running any more
RETRY_AFTER_S = (60, 300, 900)
GB = 1_000_000_000
MB = 1_000_000

# Sizes when a library has no metadata and Hugging Face can't be asked (measured on the default models).
WHISPER_SIZES = {"tiny": 75 * MB, "base": 145 * MB, "small": 485 * MB, "medium": 1530 * MB, "large-v3-turbo": 1620 * MB,
                 "turbo": 1620 * MB, "distil": 1510 * MB, "large": 3090 * MB}
DEMUCS_SIZE = 84 * MB
DEMUCS_TORCH_FILE = "955717e8-8726e21a.th"  # htdemucs from the legacy (torch hub) repo, demucs < 4.1
EASYOCR_DETECTOR = 83 * MB  # craft_mlt_25k
EASYOCR_PER_LANGUAGE = 16 * MB


@dataclass
class ModelSpec:
    key: str                              # embedder, reranker, whisper, demucs, easyocr
    label: str                            # what the app shows: "Speech recognition"
    size: int                             # expected bytes on disk when ready
    paths: list[Path]                     # where its files land (bytes here = progress)
    prepare: Callable[[], Any]            # downloads (or loads) it; raises on failure
    repo: str | None = None               # Hugging Face repo, to refine `size` from its file list
    patterns: list[str] | None = None     # files of `repo` that are downloaded (None = all)
    exact: bool = False                   # size from the library's metadata
    state: str = "waiting"                # waiting | downloading | ready | failed
    done: int = 0
    error: str | None = None
    # Libraries with no download-only call (EasyOCR, Demucs) load the model to fetch it: when its files are already
    # on disk, the warm-up skips that load (the pipeline still downloads anything missing, under `model_lock`).
    skip_if_present: bool = False


# ---------------------------------------------------------------------------------------------------- where files go

def hf_hub_cache() -> Path:
    from huggingface_hub import constants

    return Path(constants.HF_HUB_CACHE)


def hf_repo_dir(cache: Path, repo: str) -> Path:
    """The folder huggingface_hub keeps `repo` in under `cache` (fastembed's lowercase legacy names included)."""
    name = "models--" + repo.replace("/", "--")
    if cache.is_dir() and not (cache / name).exists():
        for p in cache.iterdir():
            if p.name.lower() == name.lower():
                return p
    return cache / name


def torch_hub_checkpoints() -> Path:
    home = os.environ.get("TORCH_HOME") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "torch")
    return Path(home) / "hub" / "checkpoints"


def easyocr_dir() -> Path:
    base = os.environ.get("EASYOCR_MODULE_PATH") or os.environ.get("MODULE_PATH") or os.path.expanduser("~/.EasyOCR/")
    return Path(base) / "model"


def disk_bytes(paths: list[Path]) -> int:
    """Bytes of the files under `paths`, each counted once. A Hugging Face snapshot links to its blobs: in the repo's
    own folder (counted there) or, with newer huggingface_hub, in a `blobs` folder shared by every repo in the cache,
    so a link's target is counted too, unless it was already."""
    total = 0
    seen: set[tuple[int, int]] = set()

    def add(st) -> None:
        nonlocal total
        if (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            total += st.st_size
    stack = [p for p in paths]
    while stack:
        p = stack.pop()
        try:
            with os.scandir(p) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(Path(e.path))
                        elif e.is_file(follow_symlinks=False):
                            add(e.stat(follow_symlinks=False))
                        elif e.is_symlink() and e.is_file(follow_symlinks=True):
                            add(e.stat(follow_symlinks=True))
                    except OSError:
                        continue
        except (FileNotFoundError, NotADirectoryError, PermissionError):
            if p.is_file() and not p.is_symlink():
                add(p.stat())
    return total


# ---------------------------------------------------------------------------------------------------- the plan

def _fastembed_description(kind: str, model: str):
    """(model class, description) from fastembed's own model list, or None for a model it doesn't list."""
    try:
        if kind == "embed":
            from fastembed import TextEmbedding as Registry

            from app.pipeline.index import register_extra_models

            register_extra_models()

            classes = Registry.EMBEDDINGS_REGISTRY
        else:
            from fastembed.rerank.cross_encoder import TextCrossEncoder as Registry

            classes = Registry.CROSS_ENCODER_REGISTRY
        for cls in classes:
            for d in cls._list_supported_models():
                if d.model.lower() == model.lower():
                    return cls, d
    except Exception:  # noqa: BLE001 — a fastembed without these internals: load the model instead
        log.debug("fastembed model list unavailable", exc_info=True)
    return None


def _fastembed_spec(key: str, label: str, kind: str, model: str, cache: Path) -> ModelSpec:
    found = _fastembed_description(kind, model)
    if found is None:
        def load():
            from app.pipeline.index import CrossEncoderReranker, FastEmbedder

            if kind == "embed":
                FastEmbedder(model).embed(["warm up"], kind="query")
            else:
                CrossEncoderReranker(model).score("warm up", ["warm up"])
        return ModelSpec(key, label, 1 * GB, [cache], load)
    cls, desc = found

    def download():
        cls.download_model(desc, str(cache))
    repo = desc.sources.hf
    return ModelSpec(key, label, int(desc.size_in_GB * GB), [hf_repo_dir(cache, repo)] if repo else [cache], download,
                     exact=True)


def _whisper_spec(engine: str, model: str) -> ModelSpec | None:
    from app.pipeline.transcribe import faster_whisper_model, mlx_repo

    if engine == "mlx-whisper":
        repo = mlx_repo(model)
        patterns = None

        def download():
            from huggingface_hub import snapshot_download

            snapshot_download(repo_id=repo)  # what mlx_whisper.load_models does on first use
    else:
        name = faster_whisper_model(model)
        if os.path.isdir(name):
            return None  # a local model: nothing to download
        try:
            from faster_whisper.utils import _MODELS

            repo = _MODELS.get(name, name)
        except Exception:  # noqa: BLE001
            repo = name
        patterns = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]

        def download():
            from faster_whisper.utils import download_model

            download_model(name)  # what WhisperModel does on first use
    if "/" not in repo:
        return None
    guess = next((v for k, v in WHISPER_SIZES.items() if k in model), WHISPER_SIZES["large-v3-turbo"])
    return ModelSpec("whisper", "Speech recognition", guess, [hf_repo_dir(hf_hub_cache(), repo)], download, repo=repo,
                     patterns=patterns)


def plan(settings=None) -> list[ModelSpec]:
    """The models the current config needs, in the order a save needs them."""
    from app.config import get_settings

    s = settings or get_settings()
    specs: list[ModelSpec] = []
    steps = s.pipeline

    visual = steps.step("visual")
    if visual.enabled:
        langs = list(getattr(visual, "ocr_languages", ["en", "hi"]))

        def easyocr_load():
            with model_lock("easyocr"):
                import easyocr

                easyocr.Reader(langs, gpu=False, verbose=False)
        others = len([lang for lang in langs if lang != "en"]) or 1
        specs.append(ModelSpec("easyocr", "On-screen text", EASYOCR_DETECTOR + others * EASYOCR_PER_LANGUAGE,
                               [easyocr_dir()], easyocr_load, skip_if_present=True))

    tr = steps.step("transcribe")
    if tr.enabled:
        from app.pipeline.transcribers import get_engine

        try:
            engine = get_engine(getattr(tr, "engine", "auto")).name
        except ValueError:
            engine = None
        from app.pipeline.transcribe import AudioCleaner

        # The pipeline's own rule ("auto" = only on an NVIDIA GPU), so no Demucs download where it would never run
        if engine and AudioCleaner(getattr(tr, "device", None), getattr(tr, "separate_vocals", "auto")).separating():
            def demucs_load():
                from demucs.pretrained import get_model

                get_model("htdemucs")
            specs.append(ModelSpec("demucs", "Music removal", DEMUCS_SIZE,
                                   [hf_repo_dir(hf_hub_cache(), "adefossez/HTDemucs"),
                                    torch_hub_checkpoints() / DEMUCS_TORCH_FILE],
                                   demucs_load, repo="adefossez/HTDemucs", skip_if_present=True))
        if engine in ("mlx-whisper", "faster-whisper"):
            if spec := _whisper_spec(engine, getattr(tr, "model", "large-v3-turbo")):
                specs.append(spec)

    cache = Path(s.model_cache_dir).resolve()  # where app.pipeline.index keeps fastembed's models
    from app.search_models import embed_model, rerank_model  # the install's own (recorded) models

    specs.append(_fastembed_spec("embedder", "Search by meaning", "embed", embed_model(s), cache))
    specs.append(_fastembed_spec("reranker", "Search ranking", "rerank", rerank_model(s), cache))
    return specs


def hf_repo_size(repo: str, patterns: list[str] | None = None) -> int | None:
    """Total size of `repo`'s files (those matching `patterns`) from Hugging Face; None when it can't be asked."""
    from fnmatch import fnmatch

    try:
        from huggingface_hub import HfApi

        info = HfApi().model_info(repo, files_metadata=True, timeout=10)
        sizes = [f.size or 0 for f in info.siblings or []
                 if patterns is None or any(fnmatch(f.rfilename, p) for p in patterns)]
        return sum(sizes) or None
    except Exception:  # noqa: BLE001 — offline, rate-limited, private: keep the estimate
        return None


# ---------------------------------------------------------------------------------------------------- locks

@contextmanager
def model_lock(key: str, data_dir: Path | None = None):
    """Held while a model downloads or loads for the first time, by the warm-up and by the pipeline: a save that needs
    the model waits here instead of starting a second download over the first (EasyOCR writes to a fixed temp file)."""
    from filelock import FileLock

    d = Path(data_dir or _data_dir()) / ".model-locks"
    d.mkdir(parents=True, exist_ok=True)
    with FileLock(str(d / f"{key}.lock")):
        yield


def _data_dir() -> Path:
    from app.config import get_settings

    return Path(get_settings().data_dir)


# ---------------------------------------------------------------------------------------------------- progress

class Progress:
    """The warm-up's state, written to DATA_DIR/models.json as it changes and every POLL_S while downloading."""

    def __init__(self, specs: list[ModelSpec], path: Path, clock: Callable[[], float] = time.time):
        self.specs, self.path, self.clock = specs, path, clock
        self.state = "checking"
        self.started_at = clock()
        self.finished_at: float | None = None
        self.retry_at: float | None = None
        self.samples: deque[tuple[float, int]] = deque(maxlen=60)
        self.lock = threading.Lock()

    def measure(self) -> None:
        for m in self.specs:
            on_disk = disk_bytes(m.paths)
            if m.state == "ready":
                m.done = m.size = max(on_disk, 0) or m.size
            else:
                m.done = min(on_disk, m.size)

    def eta_s(self, done: int, total: int) -> int | None:
        now = self.clock()
        self.samples.append((now, done))
        while len(self.samples) > 1 and now - self.samples[0][0] > 60:
            self.samples.popleft()
        t0, d0 = self.samples[0]
        if now - t0 < 4 or done <= d0:
            return None
        rate = (done - d0) / (now - t0)
        return int((total - done) / rate) if rate > 0 else None

    def snapshot(self) -> dict:
        with self.lock:
            self.measure()
            total = sum(m.size for m in self.specs)
            done = sum(m.done for m in self.specs)
            current = next((m for m in self.specs if m.state == "downloading"), None)
            return {
                "state": self.state, "total_bytes": total, "done_bytes": done,
                "eta_s": self.eta_s(done, total) if self.state == "downloading" else None,
                "current": current.label if current else None,
                "models": [{"key": m.key, "label": m.label, "state": m.state, "size": m.size, "done": m.done,
                            "error": m.error} for m in self.specs],
                "started_at": self.started_at, "finished_at": self.finished_at, "retry_at": self.retry_at,
                "updated_at": self.clock(),
            }

    def write(self) -> dict:
        snap = self.snapshot()
        write_status(self.path, snap)
        return snap


def write_status(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, path)


def read_status(data_dir: Path | str, now: float | None = None) -> dict | None:
    """What /api/stats reports: the latest warm-up status, or None when no worker has written one yet. A status that
    says "downloading" but hasn't been updated for STALE_AFTER_S is reported as "paused" (the worker stopped)."""
    try:
        data = json.loads((Path(data_dir) / STATUS_FILE).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    now = time.time() if now is None else now
    if data.get("state") in ("checking", "downloading") and now - float(data.get("updated_at") or 0) > STALE_AFTER_S:
        data["state"], data["eta_s"] = "paused", None
    return {k: data.get(k) for k in ("state", "total_bytes", "done_bytes", "eta_s", "current", "retry_at")} | {
        "models": [{k: m.get(k) for k in ("key", "label", "state", "size", "done", "error")}
                   for m in data.get("models") or [] if isinstance(m, dict)]}


# ---------------------------------------------------------------------------------------------------- the warm-up

def _prepare(progress: Progress, m: ModelSpec) -> None:
    with progress.lock:
        if m.skip_if_present and disk_bytes(m.paths) >= m.size * 0.9:
            m.state = "ready"
            return
        m.state, m.error = "downloading", None
    progress.write()
    t0 = time.monotonic()
    try:
        m.prepare()
    except Exception as e:  # noqa: BLE001 — keep going with the others; retried later
        log.warning("model %s: download failed: %s", m.key, e)
        with progress.lock:
            m.state, m.error = "failed", f"{type(e).__name__}: {e}"[:300]
    else:
        with progress.lock:
            m.state = "ready"
        log.info("model %s ready (%.0f MB, %.0fs)", m.key, disk_bytes(m.paths) / MB, time.monotonic() - t0)
    progress.write()


def warm_up(specs: list[ModelSpec], data_dir: Path, refine: Callable[[str, list[str] | None], int | None] | None = hf_repo_size,
            sleep: Callable[[float], None] = time.sleep, stop: threading.Event | None = None) -> dict:
    """Prepare every model in `specs`, writing progress to data_dir/models.json. Returns the final status."""
    stop = stop or threading.Event()
    progress = Progress(specs, Path(data_dir) / STATUS_FILE)
    if refine:
        for m in specs:
            if m.repo and not m.exact and (size := refine(m.repo, m.patterns)):
                m.size = size
    progress.state = "downloading"
    progress.write()

    ticker_stop = threading.Event()

    def tick():
        while not ticker_stop.wait(POLL_S):
            try:
                progress.write()
            except Exception:  # noqa: BLE001
                log.debug("couldn't write the model status", exc_info=True)
    ticker = threading.Thread(target=tick, name="models-progress", daemon=True)
    ticker.start()
    try:
        attempts = 0
        while True:
            for m in specs:
                if m.state != "ready" and not stop.is_set():
                    _prepare(progress, m)
            failed = [m for m in specs if m.state == "failed"]
            if not failed or attempts >= len(RETRY_AFTER_S) or stop.is_set():
                break
            wait = RETRY_AFTER_S[attempts]
            attempts += 1
            with progress.lock:
                progress.state, progress.retry_at = "failed", time.time() + wait
            progress.write()
            sleep(wait)
            with progress.lock:
                progress.state, progress.retry_at = "downloading", None
    finally:
        ticker_stop.set()
        ticker.join(timeout=5)
    with progress.lock:
        progress.state = "failed" if any(m.state == "failed" for m in specs) else "ready"
        progress.finished_at, progress.retry_at = time.time(), None
    return progress.write()


def start(settings=None) -> threading.Thread | None:
    """Start the warm-up on a background thread, unless another process is already running one. Never raises."""
    from filelock import FileLock, Timeout

    from app.config import get_settings

    s = settings or get_settings()
    data_dir = Path(s.data_dir)
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        lock = FileLock(str(data_dir / LOCK_FILE))
        lock.acquire(timeout=0)
    except Timeout:
        log.info("model warm-up: another worker is already on it")
        return None
    except Exception:  # noqa: BLE001
        log.exception("model warm-up couldn't start")
        return None

    def run():
        try:
            specs = plan(s)
            log.info("model warm-up: %s", ", ".join(f"{m.key} (~{m.size / MB:.0f} MB)" for m in specs))
            final = warm_up(specs, data_dir)
            log.info("model warm-up %s: %.1f GB", final["state"], final["total_bytes"] / GB)
        except Exception:  # noqa: BLE001 — the pipeline still downloads on first use
            log.exception("model warm-up failed")
        finally:
            lock.release()
    t = threading.Thread(target=run, name="models-warm-up", daemon=True)
    t.start()
    return t
