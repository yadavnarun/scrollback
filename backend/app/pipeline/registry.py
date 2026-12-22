"""The processing pipeline as plugins: each step is an object registered here, and the worker builds each save's
step list from this registry plus the config (`pipeline.steps.<name>.enabled`, `pipeline.per_source.<kind>.skip`).

A step is any object (or class / zero-argument factory) with

    name: str                         # stored as the item's current_step while it runs: [a-z0-9_], max 20 chars
    label: str                        # shown in the app ("Reading images")
    description: str                  # one line for Settings › Pipeline
    order: int = 100                  # position hint; built-ins use 10..80 (fetch=10 … index=80)
    starts_with: str | None = None    # optional: start this step's background work when that earlier step starts
    after: tuple[str, ...] = ()       # must run after these steps (when they exist)
    before: tuple[str, ...] = ()      # must run before these steps
    requires: tuple[str, ...] = ()    # skipped for an item when one of these is turned off/skipped for it
    Options: type[StepOptions]        # pydantic model of its options (config key pipeline.steps.<name>)
    def applies_to(self, item, options) -> bool    # checked right before it runs; False = skip for this item
    def run(self, ctx: StepContext) -> None        # do the work; raise to fail the item at this step
    def begin(self, ctx) -> Future | None          # optional, with starts_with: start the database-free part early
                                                   # (e.g. on side_lane()); `run` then gets it as ctx.pending

registered under the `scrollback.steps` entry-point group (see docs/extending.md). Built-in names can't be reused.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import entry_points
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from pydantic import Field, field_validator

from app.config import StepConfigBase

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.config import Settings
    from app.models import Reel
    from app.storage import Storage

log = logging.getLogger("scrollback.steps")
ENTRY_POINT_GROUP = "scrollback.steps"
NAME = re.compile(r"^[a-z][a-z0-9_]{0,19}$")


class StepOptions(StepConfigBase):
    """Base class for a step's options. Every step has `enabled`; subclass to add your own (unknown keys are rejected)."""
    enabled: bool = Field(True, description="Run this step for new saves. Reprocess to apply a change to older ones.")


@dataclass
class StepContext:
    """What a step's `run` gets."""
    session: "Session"
    item: "Reel"
    storage: "Storage"
    deps: Any                 # app.pipeline.steps.Deps: fetchers, transcriber, OCR, AI clients, embedder, …
    options: StepOptions      # this step's options from the config
    settings: "Settings"      # the whole config, as of the start of this job
    pending: Future | None = None  # what this step's `begin` started early (None: it didn't, so do it all in `run`)

    @property
    def reel(self) -> "Reel":
        return self.item


_SIDE_LANE: ThreadPoolExecutor | None = None


def side_lane() -> ThreadPoolExecutor:
    """The worker's second thread, for step work that overlaps the job thread (frames and OCR while Whisper runs,
    the edit analysis while notes are written). One long-lived thread, so the models used there always run on the
    same thread (as the job thread does for MLX Whisper), and at most one side job runs at a time."""
    global _SIDE_LANE
    if _SIDE_LANE is None:
        _SIDE_LANE = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reel-side")
    return _SIDE_LANE


class Step:
    """Convenience base class for steps (plugins may also just duck-type the attributes)."""
    name: ClassVar[str] = ""
    label: ClassVar[str] = ""
    description: ClassVar[str] = ""
    doing: ClassVar[str] = "processing it"      # "… while {doing}" in crash messages
    failure: ClassVar[str] = "Something went wrong while processing this. Tap Retry, or delete it."
    order: ClassVar[int] = 100
    after: ClassVar[tuple[str, ...]] = ()
    before: ClassVar[tuple[str, ...]] = ()
    requires: ClassVar[tuple[str, ...]] = ()
    starts_with: ClassVar[str | None] = None
    required: ClassVar[bool] = False             # can't be turned off (fetch)
    builtin: ClassVar[bool] = False
    Options: ClassVar[type[StepOptions]] = StepOptions

    def applies_to(self, item: "Reel", options: StepOptions) -> bool:
        return True

    def run(self, ctx: StepContext) -> None:
        raise NotImplementedError

    def __repr__(self) -> str:
        return f"<step {self.name}>"


# ---------------------------------------------------------------------------------------------------------------
# Built-in steps
# ---------------------------------------------------------------------------------------------------------------

def _long_video_s(ctx: StepContext) -> float:
    dep = getattr(ctx.deps, "long_video_s", None)
    return dep if dep is not None else ctx.settings.pipeline.long_video_s


class FetchOptions(StepOptions):
    render_js: Literal["off", "auto"] = Field(
        "off", description="Pages that build their text with JavaScript: off = explain that the page needs JavaScript; "
                           "auto = render them in headless Chromium when too little text comes back (needs the optional "
                           "Playwright extra: uv sync --extra render && uv run playwright install chromium).")
    render_timeout_s: int = Field(30, ge=5, le=300, description="render_js: auto — seconds to wait for a page to load in the browser.")
    max_document_mb: int = Field(50, ge=1, le=2000, description="Largest document (PDF, Word, EPUB, …) read from a link or an upload, in MB.")
    max_audio_mb: int = Field(300, ge=1, le=5000, description="Largest audio/video file read from a link (podcast episodes), in MB. "
                                                              "Uploads are capped at 95 MB (Cloudflare's free plan limit).")
    gitea_hosts: list[str] = Field(["codeberg.org", "gitea.com"], description="Gitea/Forgejo servers whose repositories, files and "
                                   "issues are read through their public API (add your self-hosted one, e.g. git.example.org).")
    gitlab_hosts: list[str] = Field(["gitlab.com"], description="GitLab servers read through their public API (add self-hosted ones).")
    comments: int = Field(40, ge=0, le=200, description="How many top comments to read with a YouTube video, Instagram reel or "
                          "Bluesky post, for how people reacted and how it was made. Instagram shows about a dozen. "
                          "Commenters' names aren't kept. 0 = don't read comments.")
    youtube_auto_captions_over_s: int = Field(
        900, ge=0, description="YouTube videos longer than this (seconds) without creator subtitles use YouTube's automatic "
                               "captions instead of being transcribed here (minutes of Whisper per hour of video). "
                               "Shorter videos are always transcribed, which is more accurate. 0 = never use them.")

    @field_validator("render_js", mode="before")
    @classmethod
    def _yaml_off(cls, v):
        # YAML 1.1 reads an unquoted `off`/`on` as false/true
        return {False: "off", True: "auto"}.get(v, v) if isinstance(v, bool) else v


class FetchStep(Step):
    name, label, order, builtin, required = "fetch", "Downloading", 10, True, True
    description = "Download the post, video, page, document or upload."
    doing = "downloading it"
    failure = "Couldn't download this. Check the link, or tap Retry later."
    Options = FetchOptions

    def run(self, ctx):
        from app.pipeline.fetch import fetch_step

        if ctx.item.kind not in ctx.deps.fetchers:
            raise ValueError(f"No fetcher for {ctx.item.kind} items")
        fetcher = ctx.deps.fetchers[ctx.item.kind]
        for f in (fetcher, ctx.deps.fetchers.get("web")):  # the link reader (also used by documents, HN, Reddit…)
            if callable(getattr(f, "configure", None)):
                f.configure(ctx.options)
        fetch_step(ctx.session, ctx.item, ctx.storage, fetcher)


class MediaStep(Step):
    name, label, order, builtin = "media", "Preparing video", 20, True
    description = "Thumbnail, audio track and a small 480p copy of videos."
    doing = "preparing its video"
    failure = "Couldn't open this item's video. Tap Retry, or delete it."

    def run(self, ctx):
        from app.pipeline.media import media_step

        media_step(ctx.session, ctx.item, ctx.storage, _long_video_s(ctx))


class VisualOptions(StepOptions):
    max_keyframes: int = Field(10, ge=1, le=40, description="Most frames (or attached images) kept per save and shown to the AI.")
    ocr_languages: list[str] = Field(["en", "hi"], min_length=1, description="EasyOCR language codes for on-screen text (Latin text is read by RapidOCR either way).")
    device: Literal["auto", "cpu", "cuda", "mps"] = Field(
        "auto", description="Where shot detection (TransNetV2) and EasyOCR run: auto = NVIDIA GPU, else Apple GPU, else CPU.")


class VisualStep(Step):
    name, label, order, builtin = "visual", "Reading images", 40, True
    description = "Shot detection, keyframes and on-screen text (OCR). Runs alongside transcription."
    doing = "reading its images"
    failure = "Couldn't read this item's images or video frames. Tap Retry, or delete it."
    Options = VisualOptions
    starts_with = "transcribe"  # frames and OCR on the side lane while Whisper runs on the job thread

    def applies_to(self, item, options):
        return item.kind != "audio"  # nothing to look at (cover art is just the thumbnail)

    def _prepare(self, ctx) -> int:
        _set_ocr_languages(ctx.deps.ocr, ctx.options.ocr_languages)
        _set_torch_device(ctx.deps, getattr(ctx.options, "device", "auto"))
        return getattr(ctx.deps, "max_keyframes", None) or ctx.options.max_keyframes

    def begin(self, ctx):
        from app.pipeline.devices import gpu_section, torch_device
        from app.pipeline.visual import visual_compute, visual_inputs

        frames = self._prepare(ctx)
        inputs = visual_inputs(ctx.item, ctx.storage, frames)  # read on this thread; the side lane never sees the DB
        device = torch_device(getattr(ctx.options, "device", "auto"))

        def work():
            with gpu_section(device):  # never alongside Demucs on the same GPU
                return visual_compute(**inputs, shots=ctx.deps.shots, ocr=ctx.deps.ocr)
        return side_lane().submit(work)

    def run(self, ctx):
        from app.pipeline.visual import visual_step

        frames = self._prepare(ctx)
        visual_step(ctx.session, ctx.item, ctx.storage, ctx.deps.shots, ctx.deps.ocr, frames, _long_video_s(ctx),
                    pending=ctx.pending)


def _set_ocr_languages(ocr: Any, languages: list[str]) -> None:
    """Point the EasyOCR engine (alone or inside HybridOcr) at the configured languages; readers are cached per set."""
    from app.pipeline.visual import EasyOcrEngine

    for engine in (ocr, getattr(ocr, "easy", None)):
        if isinstance(engine, EasyOcrEngine):
            engine.languages = list(languages)


def _set_torch_device(deps: Any, device: str) -> None:
    """Point the PyTorch-based visual models at the configured device (None = auto)."""
    from app.pipeline.visual import EasyOcrEngine, TransNetShotDetector

    ocr = getattr(deps, "ocr", None)
    for engine in (getattr(deps, "shots", None), ocr, getattr(ocr, "easy", None)):
        if isinstance(engine, (TransNetShotDetector, EasyOcrEngine)):
            engine.device = None if device == "auto" else device


def _engine_enum(schema: dict) -> None:
    from app.pipeline.transcribers import engine_names

    schema["enum"] = engine_names()


class TranscribeOptions(StepOptions):
    engine: str = Field("auto", json_schema_extra=_engine_enum,
                        description="Speech-to-text engine: auto (MLX Whisper on Apple Silicon, faster-whisper elsewhere), "
                                    "mlx-whisper, faster-whisper, api (a transcription service), or an installed plugin.")
    model: str = Field("large-v3-turbo", description="Whisper model for the local engines (WHISPER_MODEL): a size (tiny, base, small, "
                                                      "medium, large-v3, large-v3-turbo) or a Hugging Face repo for that engine.")
    language: str | None = Field(None, description="Force a spoken language (ISO code, e.g. \"en\", \"hi\"). Empty = detect it per save.")
    device: Literal["auto", "cpu", "cuda", "mps"] = Field(
        "auto", description="Where vocal separation (Demucs) and faster-whisper run: auto = NVIDIA GPU, else Apple GPU, else CPU. "
                            "MLX Whisper always uses the Apple GPU; faster-whisper treats mps as cpu.")
    compute_type: str = Field("auto", description="faster-whisper precision: auto (float16 on a GPU, int8 on the CPU), or a CTranslate2 "
                                                  "type such as int8_float16 or float32.")
    beam_size: int = Field(5, ge=1, le=10, description="faster-whisper beam size: 1 is fastest (greedy), 5 is more accurate.")
    separate_vocals: Literal["auto", "on", "off"] = Field(
        "auto", description="Remove music before transcribing (Demucs), once speech has been found in the original mix. "
                            "auto = only on an NVIDIA GPU, where it is cheap; on a CPU or Apple GPU it made Whisper about 3x "
                            "slower and less accurate on real saves. on = always (true), off = never (false).")
    temperature_fallback: int = Field(1, ge=0, le=5, description="Whisper retries a stretch it decoded badly at a higher "
                                      "temperature (0.2 more each time): at most this many retries. Each retry decodes "
                                      "the stretch again, and late retries mostly add made-up text.")
    api_model: str = Field("openai/whisper-1", description="engine: api — the LiteLLM transcription model, e.g. openai/whisper-1, "
                                                          "groq/whisper-large-v3-turbo. Keys come from the environment (OPENAI_API_KEY, GROQ_API_KEY, …).")
    api_base: str | None = Field(None, description="engine: api — a custom OpenAI-compatible endpoint (e.g. a self-hosted Whisper server).")
    api_timeout_s: int = Field(300, ge=10, le=3600, description="engine: api — seconds before one transcription request is abandoned.")

    @field_validator("separate_vocals", mode="before")
    @classmethod
    def _separate_bool(cls, v):
        # true/false from older configs (and YAML 1.1's unquoted on/off) mean on/off
        return {True: "on", False: "off"}.get(v, v) if isinstance(v, bool) else v

    @field_validator("engine")
    @classmethod
    def _known_engine(cls, v: str) -> str:
        from app.pipeline.transcribers import engine_names

        names = engine_names()
        if v not in names:
            raise ValueError(f"unknown engine {v!r} (known: {', '.join(names)})")
        return v


class TranscribeStep(Step):
    name, label, order, builtin = "transcribe", "Transcribing", 30, True
    description = "Speech to text (speech regions only) with Whisper: MLX, faster-whisper or a service."
    doing = "transcribing its audio"
    failure = "Couldn't transcribe this item's audio. Tap Retry."
    Options = TranscribeOptions

    def run(self, ctx):
        from app.pipeline.transcribe import transcribe_step

        t = ctx.deps.transcriber
        if callable(getattr(t, "configure", None)):  # app.pipeline.transcribers.ConfiguredTranscriber (the worker's)
            t.configure(ctx.options)
        else:  # a transcriber object handed in directly (tests, older plugins)
            if hasattr(t, "model") and isinstance(t.model, str):
                t.model = ctx.options.model
            if hasattr(t, "language"):
                t.language = ctx.options.language
        transcribe_step(ctx.session, ctx.item, ctx.storage, t)


class UnderstandOptions(StepOptions):
    max_key_points: int = Field(8, ge=1, le=30, description="Most key points written per save.")
    max_key_points_long: int = Field(12, ge=1, le=30, description="Most key points for long saves (transcript + text over long_chars).")
    long_chars: int = Field(4000, ge=500, description="A save with more text than this counts as long.")
    max_topics: int = Field(2, ge=1, le=5, description="Most topics (shelves) one save is filed under.")
    direct_chars: int = Field(60_000, ge=4000, le=400_000, description="Text up to this many characters goes to the AI in one piece; "
                                                                      "longer documents are summarised part by part first.")
    max_chunks: int = Field(8, ge=2, le=40, description="Long documents: most parts summarised separately (one AI call each, plus "
                                                       "one for the notes), so a 300-page PDF costs at most this + 1 calls.")
    chunk_chars: int = Field(40_000, ge=4000, le=200_000, description="Long documents: target size of a part, and the most of each "
                                                                     "part the AI reads (very long documents: each part's beginning).")


class UnderstandStep(Step):
    name, label, order, builtin = "understand", "Writing notes", 50, True
    description = "The AI writes the title, summary, key points, Recall questions, topics and tags."
    doing = "writing its notes"
    failure = "Couldn't write notes for this item. Tap Retry."
    Options = UnderstandOptions

    def run(self, ctx):
        from app.pipeline.understand import understand_step

        understand_step(ctx.session, ctx.item, ctx.storage, ctx.deps.analyzer, options=ctx.options)


class VerifyOptions(StepOptions):
    mode: Literal["off", "check", "check+rewrite"] = Field(
        "check+rewrite", description="off = no check; check = a fast model checks the notes against the sources and trims "
                                     "unsupported or vague points; check+rewrite = also re-writes misleading notes once.")
    rewrite_below_score: int = Field(55, ge=0, le=100, description="Re-write when the check scores the notes below this (0-100).")
    rewrite_unsupported_fraction: float = Field(0.3, ge=0, le=1, description="…or when more than this share of key points is unsupported.")
    rewrite_timeout_s: int = Field(150, ge=10, le=1800, description="Cap on the re-write: give up on it (keep the first draft) after this many seconds.")


class VerifyStep(Step):
    name, label, order, builtin = "verify", "Checking notes", 60, True
    description = "A second, cheaper model fact-checks the notes against the save's own sources."
    doing = "checking its notes"
    failure = "Couldn't check this item's notes. Tap Retry."
    requires = ("understand",)
    Options = VerifyOptions

    def applies_to(self, item, options):
        return options.mode != "off"

    def run(self, ctx):
        from app.pipeline.verify import verify_step

        rewrite = ctx.options.mode == "check+rewrite"
        verify_step(ctx.session, ctx.item, ctx.storage, ctx.deps.verifier, ctx.deps.analyzer if rewrite else None,
                    options=ctx.options)


class CraftStep(Step):
    name, label, order, builtin = "craft", "Analysing the edit", 70, True
    description = "For videos: how it was made — editing, transitions, effects — and how to recreate it. Starts " \
                  "alongside the notes and lands after them."
    doing = "analysing its video"
    failure = "Couldn't analyse how this video was made. Tap Retry."
    starts_with = "understand"  # motion, contact sheets and the craft AI call overlap the notes being written

    def applies_to(self, item, options):
        return item.kind != "audio"

    def begin(self, ctx):
        from app.pipeline.craft import craft_compute, craft_inputs

        inputs = craft_inputs(ctx.session, ctx.item, ctx.storage, ctx.deps.craft, ctx.deps.shots)
        if inputs is None:  # nothing to do (no video, no analyst, or already analysed from the same inputs)
            return None
        return side_lane().submit(craft_compute, **inputs)

    def run(self, ctx):
        from app.pipeline.craft import craft_step

        craft_step(ctx.session, ctx.item, ctx.storage, ctx.deps.craft, ctx.deps.shots, pending=ctx.pending)


class IndexStep(Step):
    name, label, order, builtin = "index", "Adding to search", 80, True
    description = "Embed everything for meaning-based search, Ask and related saves."
    doing = "adding it to search"
    failure = "Couldn't add this item to search. Tap Retry."

    def run(self, ctx):
        from app.pipeline.index import index_step

        index_step(ctx.session, ctx.item, ctx.deps.embedder)


# Notes first: understand runs as soon as the text is in (transcript + frames, read side by side), so a save shows
# its summary and key points early; verify, craft and index then refine it in place before it's marked ready.
BUILTIN_STEPS: tuple[type[Step], ...] = (FetchStep, MediaStep, TranscribeStep, VisualStep, UnderstandStep, VerifyStep,
                                         CraftStep, IndexStep)
BUILTIN_NAMES = tuple(s.name for s in BUILTIN_STEPS)


# ---------------------------------------------------------------------------------------------------------------
# Plugins and ordering
# ---------------------------------------------------------------------------------------------------------------

def _normalise(obj: Any, ep_name: str) -> Any | None:
    """Fill defaults on a duck-typed plugin step; None (logged) if it isn't usable."""
    if isinstance(obj, type) or (callable(obj) and not hasattr(obj, "run")):
        obj = obj()
    name = getattr(obj, "name", None)
    if not isinstance(name, str) or not NAME.match(name) or not callable(getattr(obj, "run", None)):
        log.warning("step plugin %r: needs a `name` ([a-z0-9_], max 20 chars) and a `run(ctx)` method; skipped", ep_name)
        return None
    if name in BUILTIN_NAMES:
        log.warning("step plugin %r: name %r clashes with a built-in step; skipped", ep_name, name)
        return None
    options = getattr(obj, "Options", None)
    if options is None or not (isinstance(options, type) and issubclass(options, StepConfigBase)):
        if options is not None:
            log.warning("step plugin %r: Options must subclass app.pipeline.registry.StepOptions; using none", name)
        options = StepOptions
    defaults = {"label": name.replace("_", " ").capitalize(), "description": "", "doing": f"running {name}",
                "failure": f"The {name} step failed. Tap Retry.", "order": 100, "after": (), "before": (),
                "requires": (), "required": False, "builtin": False, "Options": options}
    for attr, value in defaults.items():
        if attr == "Options":
            try:
                obj.Options = options
            except (AttributeError, TypeError):
                pass
        elif not hasattr(obj, attr):
            try:
                setattr(obj, attr, value)
            except (AttributeError, TypeError):
                log.warning("step plugin %r: can't set default %s; skipped", name, attr)
                return None
    if not hasattr(obj, "applies_to"):
        obj.applies_to = lambda item, options: True
    obj.after, obj.before, obj.requires = tuple(obj.after), tuple(obj.before), tuple(obj.requires)
    return obj


@lru_cache
def plugin_steps() -> tuple[Any, ...]:
    """Installed step plugins, loaded once. A plugin that fails to load is logged and skipped."""
    out: list[Any] = []
    seen = set(BUILTIN_NAMES)
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            obj = _normalise(ep.load(), ep.name)
        except Exception:  # noqa: BLE001
            log.exception("step plugin %r (%s) failed to load", ep.name, getattr(ep, "value", "?"))
            continue
        if obj is None:
            continue
        if obj.name in seen:
            log.warning("step plugin %r: a step named %r is already registered; skipped", ep.name, obj.name)
            continue
        seen.add(obj.name)
        out.append(obj)
    return tuple(out)


def _order(steps: list[Any]) -> list[Any]:
    """Topological order over after/before constraints, ties by `order` then name. Plugins caught in a cycle are
    dropped (logged); built-ins never form one."""
    while True:
        names = {s.name for s in steps}
        deps: dict[str, set[str]] = {s.name: {a for a in s.after if a in names} for s in steps}
        chain = [n for n in BUILTIN_NAMES if n in names]  # built-ins keep their relative order
        for prev, nxt in zip(chain, chain[1:], strict=False):
            deps[nxt].add(prev)
        for s in steps:
            for b in s.before:
                if b in names:
                    deps[b].add(s.name)
        rank = {s.name: (s.order, s.name) for s in steps}
        done: list[str] = []
        pending = set(names)
        while pending:
            ready = sorted((n for n in pending if deps[n] <= set(done)), key=rank.__getitem__)
            if not ready:
                break
            done.append(ready[0])
            pending.discard(ready[0])
        if not pending:
            by_name = {s.name: s for s in steps}
            return [by_name[n] for n in done]
        cyclic = [s for s in steps if s.name in pending and not getattr(s, "builtin", False)]
        log.error("pipeline step order has a cycle among %s; dropping plugin steps %s", sorted(pending),
                  [s.name for s in cyclic])
        if not cyclic:  # pragma: no cover — would mean the built-ins themselves are inconsistent
            raise RuntimeError(f"built-in pipeline steps form a cycle: {sorted(pending)}")
        steps = [s for s in steps if s not in cyclic]


@lru_cache
def _all_steps_cached(plugins: tuple) -> tuple[Any, ...]:
    return tuple(_order([cls() for cls in BUILTIN_STEPS] + list(plugins)))


def all_steps() -> tuple[Any, ...]:
    """Every registered step (built-ins + plugins), in run order."""
    return _all_steps_cached(plugin_steps())


def get_step(name: str) -> Any | None:
    return next((s for s in all_steps() if s.name == name), None)


def configured_steps(kind: str, settings: "Settings") -> list[Any]:
    """The steps a save of this kind goes through with this config: enabled, not skipped for its kind, and with
    every step it `requires` also in the list. (`applies_to` is checked again right before each step runs.)"""
    skip = settings.pipeline.skipped_for(kind)
    out: list[Any] = []
    for step in all_steps():
        opts = settings.pipeline.step(step.name)
        if not step.required and (not opts.enabled or step.name in skip):
            continue
        if any(r not in {s.name for s in out} for r in step.requires):
            continue
        out.append(step)
    return out


def describe_steps(settings: "Settings") -> list[dict]:
    """For the app: every step in order with its label, description, constraints and per-kind skips."""
    out = []
    for s in all_steps():
        skipped_for = sorted(k for k, cfg in settings.pipeline.per_source.items() if s.name in cfg.skip)
        out.append({"name": s.name, "label": s.label, "description": s.description, "builtin": bool(s.builtin),
                    "required": bool(s.required), "requires": list(s.requires), "after": list(s.after),
                    "before": list(s.before), "enabled": settings.pipeline.step(s.name).enabled,
                    "skipped_for": skipped_for})
    return out


def cache_clear() -> None:
    plugin_steps.cache_clear()
    _all_steps_cached.cache_clear()
    from app.pipeline.transcribers import cache_clear as engines_cache_clear

    engines_cache_clear()
    from app.config import _schema_model_cached

    _schema_model_cached.cache_clear()
