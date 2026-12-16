"""Speech-to-text engines for the transcribe step, as plugins — chosen with `pipeline.steps.transcribe.engine`.

Built in:

    auto             MLX Whisper on Apple Silicon, faster-whisper everywhere else (the default)
    mlx-whisper      Whisper on the Mac GPU (MLX). Apple Silicon only.
    faster-whisper   Whisper with CTranslate2: CPU (int8) or NVIDIA GPU (float16). Linux, Windows, any Mac.
    api              A transcription service through LiteLLM (OpenAI, Groq, Azure, Deepgram, OpenAI-compatible
                     servers): `api_model`, `api_base`, keys from the environment.

An engine is an object (or class / zero-argument factory) with

    name: str                                         # [a-z0-9-], what `engine:` names
    description: str                                  # one line for Settings › Pipeline / docs
    def available(self) -> str | None                 # None = usable on this machine, else why not
    def create(self, options, cleaner) -> Transcriber # options = the transcribe step's options;
                                                      # cleaner = the shared AudioCleaner (VAD + Demucs), or ignore it

registered under the `scrollback.transcribers` entry-point group (docs/extending.md). Built-in names can't be reused.
A Transcriber has `transcribe(wav: Path) -> Transcript`; subclass `app.pipeline.transcribe.SpeechRegionTranscriber`
to get vocal separation, speech-region detection and hallucination filtering for free.
"""
from __future__ import annotations

import logging
import platform
import re
import sys
from functools import lru_cache
from importlib.metadata import entry_points
from importlib.util import find_spec
from pathlib import Path
from threading import Lock
from typing import Any

log = logging.getLogger("scrollback.transcribers")
ENTRY_POINT_GROUP = "scrollback.transcribers"
NAME = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")


def is_apple_silicon() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


class MlxWhisperEngine:
    name = "mlx-whisper"
    description = "Whisper on the Mac GPU with MLX (Apple Silicon only)."

    def available(self) -> str | None:
        if not is_apple_silicon():
            return "MLX Whisper needs an Apple Silicon Mac"
        if find_spec("mlx_whisper") is None:
            return "the mlx-whisper package isn't installed (cd backend && uv sync)"
        return None

    def create(self, options, cleaner):
        from app.pipeline.transcribe import MlxWhisperTranscriber

        return MlxWhisperTranscriber(options.model, cleaner=cleaner, language=options.language)


class FasterWhisperEngine:
    name = "faster-whisper"
    description = "Whisper with CTranslate2: CPU (int8) or NVIDIA GPU (float16)."

    def available(self) -> str | None:
        if find_spec("faster_whisper") is None:
            return "the faster-whisper package isn't installed (cd backend && uv sync)"
        return None

    def create(self, options, cleaner):
        from app.pipeline.transcribe import FasterWhisperTranscriber

        return FasterWhisperTranscriber(options.model, cleaner=cleaner, language=options.language,
                                        device=options.device, compute_type=options.compute_type,
                                        beam_size=options.beam_size)


class ApiEngine:
    name = "api"
    description = "A transcription service via LiteLLM: OpenAI, Groq, Azure, Deepgram, OpenAI-compatible servers."

    def available(self) -> str | None:
        return None if find_spec("litellm") is not None else "the litellm package isn't installed"

    def create(self, options, cleaner):
        from app.pipeline.transcribe import ApiTranscriber

        return ApiTranscriber(options.api_model, cleaner=cleaner, language=options.language,
                              api_base=options.api_base, timeout_s=options.api_timeout_s)


BUILTIN_ENGINES: tuple[type, ...] = (MlxWhisperEngine, FasterWhisperEngine, ApiEngine)
BUILTIN_NAMES = ("auto",) + tuple(e.name for e in BUILTIN_ENGINES)


def _normalise(obj: Any, ep_name: str) -> Any | None:
    if isinstance(obj, type) or (callable(obj) and not hasattr(obj, "create")):
        obj = obj()
    name = getattr(obj, "name", None)
    if not isinstance(name, str) or not NAME.match(name) or not callable(getattr(obj, "create", None)):
        log.warning("transcriber plugin %r: needs a `name` ([a-z0-9-]) and a `create(options, cleaner)` method; "
                    "skipped", ep_name)
        return None
    if name in BUILTIN_NAMES:
        log.warning("transcriber plugin %r: name %r clashes with a built-in engine; skipped", ep_name, name)
        return None
    if not hasattr(obj, "description"):
        obj.description = ""
    if not callable(getattr(obj, "available", None)):
        obj.available = lambda: None
    return obj


@lru_cache
def plugin_engines() -> tuple[Any, ...]:
    """Installed engine plugins, loaded once. A plugin that fails to load is logged and skipped."""
    out: list[Any] = []
    seen = set(BUILTIN_NAMES)
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            obj = _normalise(ep.load(), ep.name)
        except Exception:  # noqa: BLE001
            log.exception("transcriber plugin %r (%s) failed to load", ep.name, getattr(ep, "value", "?"))
            continue
        if obj is None or obj.name in seen:
            continue
        seen.add(obj.name)
        out.append(obj)
    return tuple(out)


def all_engines() -> tuple[Any, ...]:
    return tuple(cls() for cls in BUILTIN_ENGINES) + plugin_engines()


def engine_names() -> list[str]:
    """What `pipeline.steps.transcribe.engine` accepts: auto, the built-ins, installed plugins."""
    return ["auto"] + [e.name for e in all_engines()]


def get_engine(name: str) -> Any:
    """The engine for a configured name; `auto` = MLX Whisper on Apple Silicon (when installed), else
    faster-whisper. An unknown name or one that can't run here raises ValueError (the item fails at transcribe with
    the reason in its error detail)."""
    if name == "auto":
        mlx = MlxWhisperEngine()
        return mlx if mlx.available() is None else FasterWhisperEngine()
    engine = next((e for e in all_engines() if e.name == name), None)
    if engine is None:
        raise ValueError(f"unknown transcription engine {name!r} (known: {', '.join(engine_names())})")
    why = engine.available()
    if why:
        raise ValueError(f"transcription engine {name!r} can't run here: {why}")
    return engine


class ConfiguredTranscriber:
    """The worker's transcriber: follows `pipeline.steps.transcribe` (engine, model, device, …) per job.

    The transcribe step calls `configure(options)` before each item; the engine's transcriber is built on first use
    and rebuilt only when an option that needs a new model changes (engine, model, device, compute type, API
    settings). Vocal separation / VAD (`AudioCleaner`) is shared across engines."""

    _REBUILD = ("engine", "model", "device", "compute_type", "beam_size", "api_model", "api_base", "api_timeout_s")

    def __init__(self, options=None, cleaner=None):
        from app.pipeline.transcribe import AudioCleaner

        self.options = options
        self.cleaner = cleaner or AudioCleaner()
        self._key: tuple | None = None
        self._impl = None
        self._lock = Lock()

    def configure(self, options) -> None:
        self.options = options

    def _current_options(self):
        if self.options is None:
            from app.config import get_settings

            self.options = get_settings().pipeline.step("transcribe")
        return self.options

    @property
    def engine_name(self) -> str:
        """The engine that will run with the current options (auto resolved)."""
        return get_engine(getattr(self._current_options(), "engine", "auto")).name

    def _transcriber(self):
        opts = self._current_options()
        self.cleaner.device = getattr(opts, "device", None)
        self.cleaner.separate = getattr(opts, "separate_vocals", "auto")
        key = tuple(getattr(opts, k, None) for k in self._REBUILD)
        with self._lock:
            if self._impl is None or key != self._key:
                engine = get_engine(getattr(opts, "engine", "auto"))
                log.info("transcription engine: %s", engine.name)
                self._impl, self._key = engine.create(opts, self.cleaner), key
            impl = self._impl
        if hasattr(impl, "language"):
            impl.language = getattr(opts, "language", None)
        if hasattr(impl, "temperatures"):
            from app.pipeline.transcribe import whisper_temperatures

            impl.temperatures = whisper_temperatures(getattr(opts, "temperature_fallback", 1))
        return impl

    def transcribe(self, wav: Path):
        return self._transcriber().transcribe(wav)


def cache_clear() -> None:
    plugin_engines.cache_clear()
