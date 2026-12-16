"""Scrollback configuration.

Where values come from, lowest to highest priority:

1. built-in defaults (the models below);
2. `scrollback.yaml` — path in `SCROLLBACK_CONFIG`, default `backend/scrollback.yaml` (see `scrollback.example.yaml`);
3. `backend/.env`;
4. the process environment.

Secrets and machine settings (database URL, access token, session secret, API keys, Reddit keys, data folder) live
only in the environment / `.env`. Everything else is grouped in sections (`ai`, `pipeline`, `recall`, `digest`,
`search`, `sources`, `prompts`) that can be set in the YAML file, in the app (Settings › Pipeline), or in the
environment with a double underscore per level (`PIPELINE__STEPS__VISUAL__MAX_KEYFRAMES=6`). The older flat
variables (`AI_PROVIDER`, `MAX_KEYFRAMES`, `WHISPER_MODEL`, `SEARCH_MAX_DISTANCE`, …) still work: see LEGACY_ENV.

`get_settings()` re-reads the YAML file when it changes (checked by mtime on every call), so workers pick up a new
config on their next job and the API on its next request, without a restart. A broken file at start-up is a
`ConfigError` naming the bad key; a file broken while running is logged and the last good config is kept.

CLI: `python -m app.config schema` (JSON Schema), `check` (validate), `show` (effective values and their source).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model, field_validator, model_validator
from pydantic_settings import (BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict,
                               YamlConfigSettingsSource)

log = logging.getLogger("scrollback.config")

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = BACKEND_DIR / "scrollback.yaml"
SCHEMA_URL = "./scrollback.schema.json"


def config_path() -> Path:
    """The YAML config file: $SCROLLBACK_CONFIG, else backend/scrollback.yaml. It doesn't have to exist."""
    p = os.environ.get("SCROLLBACK_CONFIG")
    return Path(p).expanduser() if p else DEFAULT_CONFIG_PATH


def local_timezone() -> str:
    """IANA name of this machine's timezone (e.g. Asia/Kolkata), used for day/month grouping."""
    if os.environ.get("TZ") and "/" in os.environ["TZ"]:
        return os.environ["TZ"]
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"


class ConfigError(Exception):
    """The configuration is invalid. The message names the file and the bad key(s)."""


# ---------------------------------------------------------------------------------------------------------------
# Sections (YAML-able)
# ---------------------------------------------------------------------------------------------------------------

class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class AiModels(Section):
    default: str | None = Field(None, description="One model for every task (AI_MODEL). Empty = the provider's default.")
    pipeline: str | None = Field(None, description="Understanding each save, with its frames; craft notes. Your strongest vision model.")
    ask: str | None = Field(None, description="Ask answers, topic write-ups, creator analysis, your profile.")
    fast: str | None = Field(None, description="Query planning, translation, links between saves, tidy-ups, fact checks, Deeper notes. Small and cheap.")


class AiBins(Section):
    claude: str = Field("claude", description="Path to the Claude Code CLI (CLAUDE_BIN).")
    codex: str = Field("codex", description="Path to the Codex CLI (CODEX_BIN).")
    agy: str = Field("agy", description="Path to the Antigravity CLI (AGY_BIN).")
    gemini: str = Field("gemini", description="Path to the Gemini CLI (GEMINI_BIN).")
    copilot: str = Field("copilot", description="Path to the Copilot CLI (COPILOT_BIN).")


class AiConfig(Section):
    # Docker's default is `api`: the provider CLIs aren't in the image (SCROLLBACK_DEPLOYMENT is set by its entrypoint).
    provider: str = Field(default_factory=lambda: "api" if os.environ.get("SCROLLBACK_DEPLOYMENT") == "docker"
                          else "claude-cli", description="Which AI does the work: claude-cli, codex-cli, antigravity-cli, "
                                                    "gemini-cli, copilot-cli, api, or an installed provider plugin. Default: claude-cli, or api in Docker. See docs/providers.md.")
    models: AiModels = Field(default_factory=AiModels, description="Model per task. Empty = AI_MODEL / models.default, else the provider's default.")
    timeout_s: int = Field(300, ge=10, le=3600, description="Seconds before one AI call is abandoned.")
    api_base: str | None = Field(None, description="`api` provider only: a custom endpoint (remote Ollama, an OpenAI-compatible server).")
    bins: AiBins = Field(default_factory=AiBins, description="Where the CLI binaries are, if not on the service's PATH.")


class StepConfigBase(Section):
    """Fields every pipeline step has (the step registry adds each step's own options)."""
    enabled: bool = True


class PerSourceConfig(Section):
    skip: list[str] = Field(default_factory=list, description="Steps to skip for saves of this kind.")


class PipelineConfig(Section):
    long_video_s: int = Field(900, ge=30, description="Videos longer than this keep only frames and a thumbnail, not the file (LONG_VIDEO_S).")
    overlap: bool = Field(True, description="Run independent work side by side within a save: frames and OCR while it is "
                                            "transcribed, the edit analysis while its notes are written. false = one step "
                                            "at a time (less memory, easier to debug).")
    steps: dict[str, Any] = Field(default_factory=dict, description="Per step: `enabled` plus that step's options.")
    per_source: dict[str, PerSourceConfig] = Field(default_factory=dict, description="Per kind of save (instagram, youtube, web, …): steps to skip.")

    @model_validator(mode="after")
    def _check_steps(self) -> "PipelineConfig":
        from app.pipeline.registry import all_steps

        steps = all_steps()
        known = {s.name: s for s in steps}
        problems: list[str] = []
        for name in self.steps:
            if name not in known:
                problems.append(f"pipeline.steps.{name}: unknown step (known: {', '.join(known)})")
        out: dict[str, StepConfigBase] = {}
        for s in steps:
            raw = self.steps.get(s.name, {})
            if isinstance(raw, BaseModel):
                raw = raw.model_dump()
            if raw is None:
                raw = {}
            try:
                opts = s.Options.model_validate(raw)
            except ValidationError as e:
                problems += [f"pipeline.steps.{s.name}.{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                             for err in e.errors()]
                continue
            if getattr(s, "required", False) and not opts.enabled:
                problems.append(f"pipeline.steps.{s.name}.enabled: the {s.name} step can't be turned off")
            out[s.name] = opts
        for kind, cfg in self.per_source.items():
            for i, step in enumerate(cfg.skip):
                if step not in known:
                    problems.append(f"pipeline.per_source.{kind}.skip.{i}: unknown step {step!r} (known: {', '.join(known)})")
                elif getattr(known[step], "required", False):
                    problems.append(f"pipeline.per_source.{kind}.skip.{i}: the {step} step can't be skipped")
        unknown_kinds = [k for k in self.per_source if k not in known_source_kinds()]
        problems += [f"pipeline.per_source.{k}: unknown kind of save (known: {', '.join(known_source_kinds())})"
                     for k in unknown_kinds]
        if problems:
            raise ValueError("\n".join(problems))
        object.__setattr__(self, "steps", out)
        return self

    def step(self, name: str) -> StepConfigBase:
        """This step's options (defaults for a step that isn't configured)."""
        return self.steps.get(name) or StepConfigBase()

    def skipped_for(self, kind: str) -> set[str]:
        cfg = self.per_source.get(kind)
        return set(cfg.skip) if cfg else set()


class RecallConfig(Section):
    daily_limit: int = Field(5, ge=1, le=100, description="Cards in each day's Recall.")
    desired_retention: float = Field(0.9, ge=0.7, le=0.99, description="Target chance you still remember a card when it comes back (FSRS). Higher = more frequent reviews.")
    reminder_hour: int = Field(9, ge=0, le=23, description="Hour of the day (local time) after which the daily Recall reminder is sent.")


WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class DigestConfig(Section):
    enabled: bool = Field(True, description="Write a weekly digest of what you saved.")
    weekday: Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"] = Field(
        "monday", description="The day each digest week starts. The digest of the week that just ended is written on this day.")

    @property
    def weekday_index(self) -> int:
        return WEEKDAYS.index(self.weekday)


class SearchConfig(Section):
    max_distance: float = Field(0.3, ge=0, le=2, description="How loosely meaning-based search may match (cosine distance; the reranker decides relevance). SEARCH_MAX_DISTANCE.")
    related_max_distance: float = Field(0.2, ge=0, le=2, description="How close another save must be to show as related (RELATED_MAX_DISTANCE).")
    connect_max_distance: float = Field(0.21, ge=0, le=2, description="How close earlier saves must be to be linked to a new one (CONNECT_MAX_DISTANCE).")
    rerank_min_score: float = Field(-7.0, description="Relevance floor for meaning-only matches (cross-encoder score).")
    rerank_relative_gap: float = Field(3.0, ge=0, description="…and no more than this below the best meaning-only match.")
    rerank_keyword_floor: float = Field(-3.0, description="…and at least this when the query also matched saves by keyword.")


SEARCHER_ENTRY_POINTS = "scrollback.searchers"


def searcher_names() -> list[str]:
    """What `research.engine` accepts: the built-ins (ddgs, searxng) and installed searcher plugins."""
    from importlib.metadata import entry_points

    return ["ddgs", "searxng"] + sorted({ep.name for ep in entry_points(group=SEARCHER_ENTRY_POINTS)} - {"ddgs", "searxng"})


def _searcher_enum(schema: dict) -> None:
    schema["enum"] = searcher_names()


class ResearchConfig(Section):
    mode: Literal["auto", "manual", "off"] = Field(
        "auto", description="Deeper: look up what a save mentions (papers, people, tools, ideas…) on the web and write a "
                            "cited note for each. auto = every new save; manual = only when you tap Go deeper; off = never. "
                            "Searches send short queries about your saves to the search engine below.")
    max_nodes: int = Field(5, ge=1, le=12, description="Most things researched per save.")
    sources_per_node: int = Field(3, ge=1, le=6, description="Web pages read for each thing researched.")
    daily_limit: int = Field(40, ge=0, le=1000, description="Most saves researched automatically per day (Go deeper is never limited). 0 = no automatic research.")
    refresh_days: int = Field(90, ge=1, le=3650, description="A thing researched for an earlier save is reused for this many days before it is looked up again.")
    writer: Literal["fast", "pipeline"] = Field(
        "fast", description="Which model writes each Deeper note from its sources: fast (ai.models.fast — summarising a "
                            "few pages into a cited note doesn't need more) or pipeline (your strongest model, slower and "
                            "dearer: one call per thing researched).")
    concurrency: int = Field(3, ge=1, le=8, description="Things researched at the same time (reading pages, writing notes). "
                                                        "1 = one after another.")
    engine: str = Field("ddgs", json_schema_extra=_searcher_enum,
                        description="Web search: ddgs (no key; rotates across public engines), searxng (your own SearXNG), "
                                    "or an installed searcher plugin (scrollback.searchers entry point).")
    searxng_url: str | None = Field(None, description="Your SearXNG address, e.g. http://localhost:8888 (engine: searxng; JSON output must be enabled).")

    @field_validator("engine")
    @classmethod
    def _known_engine(cls, v: str) -> str:
        names = searcher_names()
        if v not in names:
            raise ValueError(f"unknown engine {v!r} (known: {', '.join(names)})")
        return v


class ExportConfig(Section):
    obsidian_dir: Path | None = Field(None, description="Keep this folder in sync with your library as Obsidian notes (saves, Deeper notes, themes, "
                                                          "topics, names, all [[linked]]). Point it inside your Obsidian vault, e.g. ~/Obsidian/Vault/Scrollback. "
                                                          "Synced hourly and from Settings; notes you edit there are left alone. null = off.")

    def resolved_obsidian_dir(self) -> Path | None:
        if self.obsidian_dir is None:
            return None
        d = Path(self.obsidian_dir).expanduser()
        return d if d.is_absolute() else (config_path().parent / d)


class MembersConfig(Section):
    invite_expiry_hours: int = Field(72, ge=1, le=24 * 30, description="How long an invite link works (hours). Each link works once.")
    device_link_minutes: int = Field(15, ge=1, le=24 * 60, description="How long a 'Sign in another device' link works (minutes).")
    max_failed_logins: int = Field(10, ge=1, le=1000, description="Failed sign-ins or invite redemptions allowed from one address per 10 minutes before it has to wait.")


class SourceConfig(Section):
    enabled: bool = Field(True, description="Accept new saves of this kind.")


class PromptsConfig(Section):
    dir: Path | None = Field(None, description="Folder with your own prompt templates (*.j2). A file there with the same name as a built-in "
                                                "template replaces it. Relative paths are relative to this config file.")

    def resolved_dir(self) -> Path | None:
        if self.dir is None:
            return None
        d = Path(self.dir).expanduser()
        return d if d.is_absolute() else (config_path().parent / d)


SECTIONS = ("ai", "pipeline", "recall", "digest", "search", "research", "export", "members", "sources", "prompts")


def known_source_kinds() -> list[str]:
    from app.pipeline.source_registry import BUILTIN_KINDS, plugin_sources

    return list(BUILTIN_KINDS) + [p.kind for p in plugin_sources()]


# ---------------------------------------------------------------------------------------------------------------
# Backward compatibility: the flat variables of earlier versions
# ---------------------------------------------------------------------------------------------------------------

# old flat name (env var / Settings kwarg / attribute) -> path in the sectioned config. Later entries win, so
# AI_TIMEOUT_S beats CLAUDE_TIMEOUT_S.
LEGACY_ENV: dict[str, str] = {
    "ai_provider": "ai.provider",
    "ai_model": "ai.models.default",
    "ai_model_pipeline": "ai.models.pipeline",
    "ai_model_ask": "ai.models.ask",
    "ai_model_fast": "ai.models.fast",
    "claude_timeout_s": "ai.timeout_s",
    "ai_timeout_s": "ai.timeout_s",
    "ai_api_base": "ai.api_base",
    "claude_bin": "ai.bins.claude",
    "codex_bin": "ai.bins.codex",
    "agy_bin": "ai.bins.agy",
    "gemini_bin": "ai.bins.gemini",
    "copilot_bin": "ai.bins.copilot",
    "whisper_model": "pipeline.steps.transcribe.model",
    "ocr_languages": "pipeline.steps.visual.ocr_languages",
    "max_keyframes": "pipeline.steps.visual.max_keyframes",
    "long_video_s": "pipeline.long_video_s",
    "search_max_distance": "search.max_distance",
    "related_max_distance": "search.related_max_distance",
    "connect_max_distance": "search.connect_max_distance",
    "rerank_min_score": "search.rerank_min_score",
    "rerank_relative_gap": "search.rerank_relative_gap",
    "rerank_keyword_floor": "search.rerank_keyword_floor",
}
_LIST_VALUED = {"ocr_languages"}


def _legacy_value(key: str, value: Any) -> Any:
    if key in _LIST_VALUED and isinstance(value, str):
        v = value.strip()
        if v.startswith("["):
            return json.loads(v)
        return [x.strip() for x in v.split(",") if x.strip()]
    return value


def _set_path(d: dict, path: str, value: Any) -> None:
    *parents, leaf = path.split(".")
    for p in parents:
        nxt = d.get(p)
        if isinstance(nxt, BaseModel):
            nxt = nxt.model_dump()
        elif not isinstance(nxt, dict):
            nxt = {}
        d[p] = nxt
        d = nxt
    d[leaf] = value


def _get_path(d: Any, path: str) -> Any:
    for p in path.split("."):
        if isinstance(d, BaseModel):
            d = getattr(d, p)
        elif isinstance(d, dict):
            d = d[p]
        else:
            raise KeyError(path)
    return d


def legacy_to_nested(flat: dict[str, Any]) -> dict[str, Any]:
    """{"max_keyframes": "6"} -> {"pipeline": {"steps": {"visual": {"max_keyframes": "6"}}}} (keys case-insensitive)."""
    out: dict[str, Any] = {}
    lowered = {k.lower(): v for k, v in flat.items()}
    for key, path in LEGACY_ENV.items():
        if key in lowered and lowered[key] is not None and lowered[key] != "":
            _set_path(out, path, _legacy_value(key, lowered[key]))
    return out


class _LegacySource(PydanticBaseSettingsSource):
    """Reads the old flat variables from another source's raw variables (the environment, or .env)."""

    def __init__(self, settings_cls, inner: PydanticBaseSettingsSource):
        super().__init__(settings_cls)
        self.inner = inner

    def get_field_value(self, field, field_name):  # pragma: no cover — __call__ does the work
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        raw = getattr(self.inner, "env_vars", None) or {}
        return legacy_to_nested({k: v for k, v in raw.items() if k.lower() in LEGACY_ENV})


class _LegacyEnvSource(_LegacySource):
    pass


class _LegacyDotEnvSource(_LegacySource):
    pass


class _DotEnvWithoutLegacy(PydanticBaseSettingsSource):
    """The .env source minus the old flat names (which _LegacyDotEnvSource maps at the right priority; left in, they'd
    look like Settings(max_keyframes=…) arguments and beat the environment)."""

    def __init__(self, settings_cls, inner: PydanticBaseSettingsSource):
        super().__init__(settings_cls)
        self.inner = inner

    def get_field_value(self, field, field_name):  # pragma: no cover
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        return {k: v for k, v in self.inner().items() if k.lower() not in LEGACY_ENV}


# ---------------------------------------------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------------------------------------------

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_nested_delimiter="__")

    # ---- machine settings and secrets: environment / backend/.env only ----
    database_url: str = "postgresql+psycopg://reel:reel@localhost:5433/reel"
    data_dir: Path = Path("data")
    app_token: str = "change-me"
    session_secret: str = "change-me-too"
    cookie_secure: bool = True
    model_cache_dir: Path = Path(__file__).resolve().parents[2] / "data" / "models"
    frontend_dist: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    openalex_api_key: str | None = None  # optional, for Deeper's paper lookups (free key; without it a shared budget)
    allow_private_urls: bool = False  # saved links may reach private/local addresses (app.net); off = refused
    github_token: str | None = None  # optional: raises GitHub's API limit for saved repos/issues (60 → 5000 an hour)
    timezone: str = local_timezone()
    # Search models: int8 exports of multilingual-e5-large and bge-reranker-v2-m3 (1.1 GB instead of 4.5 GB, same
    # search quality: scripts/eval_retrieval.py). An install keeps the models it started with (app.search_models);
    # setting these switches, and the library is re-embedded.
    embed_model: str = "intfloat/multilingual-e5-large-int8"
    rerank_model: str = "BAAI/bge-reranker-v2-m3-int8"
    # claude-cli only, legacy (AI_MODEL_* / ai.models win when both are set)
    claude_model_pipeline: str | None = None
    claude_model_ask: str | None = None
    claude_model_fast: str | None = None

    # ---- sections: scrollback.yaml, the app, or SECTION__KEY environment variables ----
    ai: AiConfig = Field(default_factory=AiConfig)
    pipeline: PipelineConfig = Field(default_factory=PipelineConfig)
    recall: RecallConfig = Field(default_factory=RecallConfig)
    digest: DigestConfig = Field(default_factory=DigestConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    research: ResearchConfig = Field(default_factory=ResearchConfig)
    export: ExportConfig = Field(default_factory=ExportConfig)
    members: MembersConfig = Field(default_factory=MembersConfig)
    sources: dict[str, SourceConfig] = Field(default_factory=dict, validate_default=True)
    prompts: PromptsConfig = Field(default_factory=PromptsConfig)

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings,
                                   file_secret_settings):
        return (init_settings, env_settings, _LegacyEnvSource(settings_cls, env_settings),
                _DotEnvWithoutLegacy(settings_cls, dotenv_settings), _LegacyDotEnvSource(settings_cls, dotenv_settings),
                YamlConfigSettingsSource(settings_cls, yaml_file=config_path()), file_secret_settings)

    @model_validator(mode="before")
    @classmethod
    def _legacy_kwargs(cls, data: Any) -> Any:
        """Settings(max_keyframes=4, ai_provider="api") — the old flat names still work as arguments."""
        if not isinstance(data, dict):
            return data
        legacy = {k: v for k, v in data.items() if k.lower() in LEGACY_ENV}
        if not legacy:
            return data
        data = {k: v for k, v in data.items() if k.lower() not in LEGACY_ENV}
        for path_key, path in LEGACY_ENV.items():
            for k, v in legacy.items():
                if k.lower() == path_key and v is not None:
                    section, rest = path.split(".", 1)
                    cur = data.get(section)
                    cur = cur.model_dump() if isinstance(cur, BaseModel) else dict(cur or {})
                    _set_path(cur, rest, _legacy_value(path_key, v))
                    data[section] = cur
        return data

    @field_validator("sources")
    @classmethod
    def _check_sources(cls, v: dict[str, SourceConfig]) -> dict[str, SourceConfig]:
        known = known_source_kinds()
        bad = [k for k in v if k not in known]
        if bad:
            raise ValueError("; ".join(f"sources.{k}: unknown kind of save (known: {', '.join(known)})" for k in bad))
        return {k: v.get(k) or SourceConfig() for k in known}

    def source_enabled(self, kind: str) -> bool:
        cfg = self.sources.get(kind)
        return cfg.enabled if cfg else True

    # ---- the old flat attribute names, for code and plugins written against earlier versions ----
    @classmethod
    def legacy_names(cls) -> set[str]:
        return set(LEGACY_ENV)


def _legacy_property(path: str) -> property:
    def get(self):
        return _get_path(self, path)

    def set_(self, value):
        *parents, leaf = path.split(".")
        target = self
        for p in parents:
            target = target[p] if isinstance(target, dict) else getattr(target, p)
        if isinstance(target, dict):
            target[leaf] = value
        else:
            setattr(target, leaf, value)
    return property(get, set_)


for _name, _path in LEGACY_ENV.items():
    setattr(Settings, _name, _legacy_property(_path))


# ---------------------------------------------------------------------------------------------------------------
# Loading, validation, hot reload
# ---------------------------------------------------------------------------------------------------------------

_INFRA_HINT = {"database_url", "data_dir", "app_token", "session_secret", "cookie_secure", "model_cache_dir",
               "frontend_dist", "reddit_client_id", "reddit_client_secret", "timezone", "embed_model", "rerank_model"}


def read_yaml(path: Path) -> dict:
    """The YAML file as a dict ({} when missing or empty). Syntax errors -> ConfigError with the line."""
    import yaml

    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        raise ConfigError(f"{path}: not valid YAML{where}: {getattr(e, 'problem', None) or e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: the top level must be a mapping of sections ({', '.join(SECTIONS)})")
    return data


def _format_errors(e: ValidationError, prefix: str = "") -> list[str]:
    out = []
    for err in e.errors():
        loc = ".".join(str(p) for p in err["loc"])
        msg = err["msg"]
        if err["type"] == "extra_forbidden":
            top = str(err["loc"][0]) if err["loc"] else ""
            msg = ("not allowed here: machine settings and secrets go in backend/.env" if top in _INFRA_HINT
                   and len(err["loc"]) == 1 else "unknown key")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
            if "\n" in msg or msg.startswith(("pipeline.", "sources.")):  # already names its keys
                out += [prefix + m for m in msg.split("\n")]
                continue
        out.append(f"{prefix}{loc}: {msg}" if loc else f"{prefix}{msg}")
    return out


def validate_file_data(data: dict, source: str = "scrollback.yaml") -> "BaseModel":
    """Validate a YAML document strictly (unknown keys rejected, nothing from the environment)."""
    try:
        return schema_model().model_validate(data)
    except ValidationError as e:
        raise ConfigError(f"{source} is invalid:\n  " + "\n  ".join(_format_errors(e))) from e


def load_settings(**overrides) -> Settings:
    """Build Settings from defaults < YAML < .env < environment, validating the YAML strictly first."""
    path = config_path()
    validate_file_data(read_yaml(path), str(path))
    try:
        return Settings(**overrides)
    except ValidationError as e:
        raise ConfigError("Configuration is invalid (scrollback.yaml, backend/.env or the environment):\n  "
                          + "\n  ".join(_format_errors(e))) from e


_lock = threading.RLock()
_cache: dict[str, Any] = {"stamp": None, "settings": None, "error": None}


def _stamp() -> tuple:
    p = config_path()
    try:
        st = p.stat()
        return (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(p), None, None)


def get_settings() -> Settings:
    """The current settings. Re-read when scrollback.yaml changes; if the new file is invalid, the last good settings
    are kept (and the error logged and shown in Settings › Pipeline). The very first load raises ConfigError."""
    stamp = _stamp()
    cached = _cache["settings"]
    if cached is not None and _cache["stamp"] == stamp:
        return cached
    with _lock:
        if _cache["settings"] is not None and _cache["stamp"] == stamp:
            return _cache["settings"]
        try:
            settings = load_settings()
        except ConfigError as e:
            if _cache["settings"] is None:
                raise
            if _cache["error"] != str(e):
                log.error("%s\nKeeping the previous configuration until the file is fixed.", e)
            _cache["error"], _cache["stamp"] = str(e), stamp
            return _cache["settings"]
        if _cache["settings"] is not None:
            log.info("configuration reloaded from %s", stamp[0])
        _cache.update(stamp=stamp, settings=settings, error=None)
        return settings


def _cache_clear() -> None:
    with _lock:
        _cache.update(stamp=None, settings=None, error=None)


get_settings.cache_clear = _cache_clear  # type: ignore[attr-defined]


def last_reload_error() -> str | None:
    """Why the current YAML file isn't in use (None when it is)."""
    get_settings()
    return _cache["error"]


# ---------------------------------------------------------------------------------------------------------------
# Schema and provenance (for the app's Settings › Pipeline page and `python -m app.config`)
# ---------------------------------------------------------------------------------------------------------------

@lru_cache
def _schema_model_cached(step_key: tuple, kinds: tuple) -> type[BaseModel]:
    from app.pipeline.registry import all_steps

    steps = {s.name: s for s in all_steps()}
    strict = ConfigDict(extra="forbid")
    step_fields = {name: (s.Options, Field(default_factory=s.Options, title=s.label, description=s.description))
                   for name, s in steps.items()}
    Steps = create_model("PipelineSteps", __config__=strict, **step_fields)  # noqa: N806
    StepName = Literal[tuple(steps)]  # type: ignore[valid-type]  # noqa: N806
    Skip = create_model("SourceSteps", __config__=strict,  # noqa: N806
                        skip=(list[StepName], Field(default_factory=list, description="Steps to skip for saves of this kind.")))
    PerSource = create_model("PerSource", __config__=strict,  # noqa: N806
                             **{k: (Skip | None, None) for k in kinds})
    Sources = create_model("Sources", __config__=strict,  # noqa: N806
                           **{k: (SourceConfig, Field(default_factory=SourceConfig)) for k in kinds})
    Pipeline = create_model(  # noqa: N806
        "Pipeline", __config__=strict,
        long_video_s=(int, PipelineConfig.model_fields["long_video_s"]),
        overlap=(bool, PipelineConfig.model_fields["overlap"]),
        steps=(Steps, Field(default_factory=Steps, description="Pipeline steps in the order they run: `enabled` plus each step's options.")),
        per_source=(PerSource, Field(default_factory=PerSource, description=PipelineConfig.model_fields["per_source"].description)),
    )
    return create_model(
        "ScrollbackConfig", __config__=ConfigDict(extra="forbid", title="Scrollback configuration"),
        ai=(AiConfig, Field(default_factory=AiConfig, description="Which AI provider and models do the work.")),
        pipeline=(Pipeline, Field(default_factory=Pipeline, description="How each save is processed.")),
        recall=(RecallConfig, Field(default_factory=RecallConfig, description="Daily Recall (spaced repetition).")),
        digest=(DigestConfig, Field(default_factory=DigestConfig, description="The weekly digest.")),
        search=(SearchConfig, Field(default_factory=SearchConfig, description="Search and related-save thresholds.")),
        research=(ResearchConfig, Field(default_factory=ResearchConfig, description="Deeper: research what each save mentions on the web.")),
        export=(ExportConfig, Field(default_factory=ExportConfig, description="Keep an Obsidian vault folder in sync.")),
        members=(MembersConfig, Field(default_factory=MembersConfig, description="Members: invite links and sign-in limits.")),
        sources=(Sources, Field(default_factory=Sources, description="Kinds of saves Scrollback accepts.")),
        prompts=(PromptsConfig, Field(default_factory=PromptsConfig, description="Your own prompt templates.")),
    )


def schema_model() -> type[BaseModel]:
    """A strict pydantic model of the YAML file for the installed steps and sources (unknown keys rejected)."""
    from app.pipeline.registry import all_steps

    return _schema_model_cached(tuple(s.name for s in all_steps()), tuple(known_source_kinds()))


def config_schema() -> dict:
    schema = schema_model().model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["description"] = ("Scrollback's scrollback.yaml. Precedence: built-in defaults < this file < backend/.env < "
                             "environment variables. Secrets stay in backend/.env. See docs/configuration.md.")
    return schema


def effective_config(settings: Settings | None = None) -> dict:
    """The sectioned config as plain JSON (no machine settings, no secrets)."""
    s = settings or get_settings()
    out = {}
    for name in SECTIONS:
        v = getattr(s, name)
        if name == "pipeline":
            out[name] = {"long_video_s": v.long_video_s, "overlap": v.overlap,
                         "steps": {k: o.model_dump(mode="json") for k, o in v.steps.items()},
                         "per_source": {k: c.model_dump(mode="json") for k, c in v.per_source.items()}}
        elif name == "sources":
            out[name] = {k: c.model_dump(mode="json") for k, c in v.items()}
        else:
            out[name] = v.model_dump(mode="json")
    if out["ai"].get("api_base"):
        out["ai"]["api_base"] = _redact_url(out["ai"]["api_base"])
    return out


def _redact_url(url: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(url)
    if parts.username or parts.password:
        host = parts.hostname or ""
        return urlunsplit(parts._replace(netloc=f"***@{host}" + (f":{parts.port}" if parts.port else "")))
    return url


def _flatten(d: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and v:
                out.update(_flatten(v, key))
            else:
                out[key] = v
    return out


def _env_origins(env: dict[str, str], where: str) -> dict[str, dict]:
    """config path -> {"source": where, "var": NAME} for the variables in `env` that set a config value."""
    out: dict[str, dict] = {}
    names = {name.lower(): name for name, value in env.items() if value not in (None, "")}
    for key, path in LEGACY_ENV.items():  # in order, so AI_TIMEOUT_S beats CLAUDE_TIMEOUT_S
        if key in names:
            out[path] = {"source": where, "var": names[key]}
    for name, value in env.items():
        key = name.lower()
        if "__" in key and key.split("__", 1)[0] in SECTIONS and value not in (None, ""):
            try:
                parsed = json.loads(value) if value and value.strip()[:1] in "[{" else None
            except ValueError:
                parsed = None
            base = key.replace("__", ".")
            if isinstance(parsed, dict):
                for sub in _flatten(parsed):
                    out[f"{base}.{sub}"] = {"source": where, "var": name}
            else:
                out[base] = {"source": where, "var": name}
    return out


def value_origins(settings: Settings | None = None) -> dict[str, dict]:
    """For every leaf of the effective config: where it comes from — {"source": "default" | "yaml" | ".env" | "env",
    "var": the environment variable when it's .env/env}. Values set in the environment are read-only in the app."""
    from dotenv import dotenv_values

    s = settings or get_settings()
    leaves = _flatten(effective_config(s))
    try:
        yaml_leaves = set(_flatten(read_yaml(config_path())))
    except ConfigError:
        yaml_leaves = set()
    env_file = s.model_config.get("env_file")
    dotenv = {k: v for k, v in dotenv_values(env_file).items() if v is not None} if env_file and Path(env_file).exists() else {}
    from_dotenv = _env_origins(dotenv, ".env")
    from_env = _env_origins(dict(os.environ), "env")

    def lookup(table: dict[str, dict], path: str) -> dict | None:
        if path in table:
            return table[path]
        parts = path.split(".")
        for i in range(len(parts) - 1, 0, -1):  # a whole list / object set at once
            if ".".join(parts[:i]) in table:
                return table[".".join(parts[:i])]
        return None

    out: dict[str, dict] = {}
    for path in leaves:
        hit = lookup(from_env, path) or lookup(from_dotenv, path)
        if hit:
            out[path] = hit
        elif path in yaml_leaves or any(path.startswith(y + ".") for y in yaml_leaves):
            out[path] = {"source": "yaml"}
        else:
            out[path] = {"source": "default"}
    return out


def _main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "check"
    if cmd == "schema":
        print(json.dumps(config_schema(), indent=2, ensure_ascii=False))
        return 0
    try:
        s = load_settings()
    except ConfigError as e:
        print(e)
        return 1
    if cmd == "check":
        print(f"{config_path()}: OK" + ("" if config_path().exists() else " (file not found; using defaults)"))
        return 0
    if cmd == "show":
        origins = value_origins(s)
        for path, value in _flatten(effective_config(s)).items():
            o = origins.get(path, {})
            src = o.get("source", "default") + (f" {o['var']}" if o.get("var") else "")
            print(f"{path} = {json.dumps(value)}  [{src}]")
        return 0
    print("usage: python -m app.config [schema|check|show]")
    return 2


if __name__ == "__main__":
    import sys

    from app.config import _main as main  # the importable module, not this __main__ copy

    raise SystemExit(main(sys.argv[1:]))
