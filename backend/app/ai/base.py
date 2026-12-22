"""The provider-neutral AI interface every caller uses, plus the shared plumbing providers build on.

A provider turns (prompt, JSON schema, system prompt, optional images) into a dict that matches the schema, and
(prompt, system prompt) into a stream of answer text. Which model it uses is chosen by `task`:

    "pipeline"  heavy per-item analysis (understand, craft)
    "ask"       user-facing answers and longer write-ups
    "fast"      small, cheap calls (query planning, translation, checks)

Shared helpers here: JSON extraction from free text, jsonschema validation with one repair retry, and error
classification that turns raw CLI/API failures into a `ProviderError` with an actionable message.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

if TYPE_CHECKING:
    from app.config import Settings

log = logging.getLogger("scrollback.ai")

Task = Literal["pipeline", "ask", "fast"]
TASKS: tuple[Task, ...] = ("pipeline", "ask", "fast")


class ProviderError(RuntimeError):
    """Any AI failure. `kind` lets the UI offer the right fix; the message says what to do."""

    def __init__(self, message: str, *, kind: str = "error", provider: str | None = None):
        super().__init__(message)
        self.kind = kind  # missing_binary | not_logged_in | rate_limited | timeout | bad_output | config | error
        self.provider = provider


def plain_message(e: "ProviderError", doing: str = "finish this") -> str:
    """What the owner sees for an AI failure: by kind, in plain words. The provider's own text (often a CLI's
    stderr) stays in the logs / error_detail."""
    if e.kind == "not_logged_in" and e.provider == "api":  # API providers have a key, not a sign-in
        return f"Your AI provider rejected the API key (or none is set), so it couldn't {doing}. See Settings › AI."
    return {
        "rate_limited": f"Your AI provider's usage limit was reached, so it couldn't {doing}. Wait a bit, then try again.",
        "not_logged_in": f"Your AI provider isn't signed in, so it couldn't {doing}. See Settings › AI.",
        "missing_binary": f"Your AI provider isn't installed on this machine, so it couldn't {doing}. See Settings › AI.",
        "config": f"Your AI provider isn't set up correctly, so it couldn't {doing}. See Settings › AI.",
        "timeout": f"The AI took too long to {doing}. Try again.",
    }.get(e.kind, f"Your AI provider couldn't {doing}. Check Settings › AI, then try again.")


@dataclass(frozen=True)
class Capabilities:
    schema: Literal["native", "prompt"]  # native = the backend enforces the JSON schema; prompt = we ask and validate
    images: Literal["native", "path", "none"]  # native = attached; path = the model reads the files itself; none
    streaming: Literal["tokens", "once"]  # tokens = incremental deltas; once = whole answer in one chunk


@dataclass
class Health:
    ok: bool
    detail: str
    binary: str | None = None
    missing_keys: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


@runtime_checkable
class Provider(Protocol):
    name: str
    capabilities: Capabilities

    def structured(self, prompt: str, schema: dict, *, task: Task, system: str, images: Sequence[Path] = (),
                   timeout: int | None = None, model: str | None = None) -> dict: ...

    def stream(self, prompt: str, *, task: Task, system: str, timeout: int | None = None,
               model: str | None = None) -> Iterator[str]: ...

    def model_for(self, task: Task, override: str | None = None) -> str | None: ...

    def health(self) -> Health: ...


# ---------- JSON helpers ----------

_FENCE = re.compile(r"```(?:json|JSON)?\s*\n?(.*?)```", re.S)


def extract_json(text: str) -> dict:
    """The first JSON object in `text`: bare, inside ``` fences, or embedded in prose. Raises ValueError."""
    text = (text or "").strip()
    if not text:
        raise ValueError("empty reply")
    candidates = [text] + [m.group(1).strip() for m in _FENCE.finditer(text)]
    for c in candidates:
        try:
            val = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(val, dict):
            return val
    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch == "{":
            try:
                val, _ = decoder.raw_decode(text, i)
            except json.JSONDecodeError:
                continue
            if isinstance(val, dict):
                return val
    raise ValueError(f"no JSON object in reply: {text[:200]!r}")


def schema_error(data: object, schema: dict) -> str | None:
    """None if `data` matches `schema`, else a short human-readable reason."""
    import jsonschema

    if not isinstance(data, dict):
        return "reply is not a JSON object"
    if not schema:
        return None
    cls = jsonschema.validators.validator_for(schema)
    err = jsonschema.exceptions.best_match(cls(schema).iter_errors(data))
    if err is None:
        return None
    where = "/".join(str(p) for p in err.absolute_path) or "(root)"
    return f"at {where}: {err.message[:300]}"


def json_instructions(schema: dict) -> str:
    """Appended to prompts for providers without native schema support."""
    return ("\n\nReply with ONLY one JSON object, no prose and no code fences. It must match this JSON Schema "
            "exactly (all required keys, no extra keys):\n" + json.dumps(schema, ensure_ascii=False))


def repair_prompt(prompt: str, reply: str, problem: str) -> str:
    from app.prompts import render

    return render("repair_json", prompt=prompt, reply=reply, problem=problem)


def is_strict_schema(schema: dict) -> bool:
    """True if every object closes its properties and requires all of them (OpenAI strict structured outputs)."""
    if not isinstance(schema, dict):
        return True
    if schema.get("type") == "object" or "properties" in schema:
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is not False or set(schema.get("required", [])) != set(props):
            return False
        if not all(is_strict_schema(v) for v in props.values()):
            return False
    for key in ("items",):
        if key in schema and not is_strict_schema(schema[key]):
            return False
    for key in ("anyOf", "oneOf", "allOf"):
        if any(not is_strict_schema(v) for v in schema.get(key, [])):
            return False
    return all(is_strict_schema(v) for v in schema.get("$defs", {}).values())


# ---------- error classification ----------

_LOGIN = ("not logged in", "not signed in", "please run /login", "login required", "please log in", "unauthorized",
          "unauthenticated", "authentication", "invalid api key", "401", "auth token", "credentials")
_RATE = ("rate limit", "rate_limit", "ratelimit", "429", "usage limit", "quota", "too many requests", "resource_exhausted",
         "limit reached", "overloaded", "weekly limit", "session limit", "hit your limit", "you've hit your", "limit · resets")


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def limit_resets_at(text: str, now: "datetime | None" = None) -> "datetime | None":
    """When a usage limit lifts, from messages like "You've hit your weekly limit · resets Dec 20 at 3:30pm
    (Asia/Calcutta)" or "… resets 9pm (Europe/Berlin)". None if the text doesn't say."""
    import re
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    m = re.search(r"resets\s+(?:(?P<mon>[A-Za-z]{3})[a-z]*\s+(?P<day>\d{1,2})\s+at\s+)?"
                  r"(?P<h>\d{1,2})(?::(?P<mi>\d{2}))?\s*(?P<ap>am|pm)?\s*(?:\((?P<tz>[^)]+)\))?", text or "", re.I)
    if not m:
        return None
    try:
        tz = ZoneInfo(m["tz"].strip()) if m["tz"] else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        tz = timezone.utc
    now = (now or datetime.now(timezone.utc)).astimezone(tz)
    hour = int(m["h"]) % 12 + (12 if (m["ap"] or "").lower() == "pm" else 0) if m["ap"] else int(m["h"])
    minute = int(m["mi"] or 0)
    if hour > 23 or minute > 59:
        return None
    if m["mon"]:
        month = _MONTHS.get(m["mon"][:3].lower())
        if not month:
            return None
        try:
            at = now.replace(month=month, day=int(m["day"]), hour=hour, minute=minute, second=0, microsecond=0)
        except ValueError:
            return None
        if at < now - timedelta(days=1):  # "resets Jan 2" seen in late December
            at = at.replace(year=at.year + 1)
    else:
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if at <= now:
            at += timedelta(days=1)
    return at.astimezone(timezone.utc)


def classify(provider: str, text: str, *, login_hint: str) -> ProviderError:
    """Map raw failure text to a ProviderError with an actionable message."""
    low = (text or "").lower()
    snippet = (text or "").strip()[-400:]
    if any(s in low for s in _RATE):
        return ProviderError(f"{provider}: rate or usage limit reached — wait a bit and retry, or switch AI_PROVIDER / "
                             f"model. ({snippet})", kind="rate_limited", provider=provider)
    if any(s in low for s in _LOGIN):
        return ProviderError(f"{provider}: not signed in or key rejected — {login_hint}. ({snippet})",
                             kind="not_logged_in", provider=provider)
    return ProviderError(f"{provider} failed: {snippet or 'no output'}", provider=provider)


# ---------- where this install keeps its settings ----------

def deployment() -> Literal["docker", "native"]:
    """How Scrollback runs here: "docker" (the image's entrypoint exports SCROLLBACK_DEPLOYMENT=docker; the image also
    sets BACKUPS=external) or "native" (deploy/run.sh on a Mac, or `uv run` from a checkout)."""
    explicit = os.environ.get("SCROLLBACK_DEPLOYMENT", "").strip().lower()
    if explicit in ("docker", "native"):
        return explicit  # type: ignore[return-value]
    return "docker" if os.environ.get("BACKUPS", "").lower() == "external" else "native"


def env_file_hint() -> str:
    """Where the owner puts keys, in the words of this install."""
    return ".env (next to docker-compose.yml)" if deployment() == "docker" else "backend/.env"


# ---------- credentials in backend/.env ----------

_CRED = re.compile(r"(_API_KEY|_API_BASE|_API_VERSION|_TOKEN|_KEY)$|^(AZURE_|AWS_|VERTEX|LITELLM_|OLLAMA_|GOOGLE_)")


def load_dotenv_credentials(env_file: str | Path = ".env") -> None:
    """pydantic-settings reads backend/.env into Settings but not into os.environ, where LiteLLM and the CLIs look
    for keys (OPENAI_API_KEY, GEMINI_API_KEY, GH_TOKEN, …). Copy credential-looking entries across, never overriding
    the real environment and never the app's own settings (APP_TOKEN, SESSION_SECRET, …)."""
    try:
        from dotenv import dotenv_values
    except ImportError:  # pragma: no cover — python-dotenv ships with pydantic-settings
        return
    path = Path(env_file)
    if not path.exists():
        return
    from app.config import Settings

    own = set(Settings.model_fields) | Settings.legacy_names()  # the app's own settings (APP_TOKEN, …) never go into the environment
    for k, v in dotenv_values(path).items():
        if v and k not in os.environ and k.lower() not in own and _CRED.search(k):
            os.environ[k] = v


def drop_blank_credentials() -> list[str]:
    """Remove credential-looking variables that are set but empty (`OPENAI_API_KEY=` in a copied .env.example reaches
    the container's environment as ""). LiteLLM counts a key as present when the variable merely exists, so a blank
    one would read as "ready" and only fail at the first save; unset, it's reported as missing. Returns the names."""
    from app.config import Settings

    own = set(Settings.model_fields) | Settings.legacy_names()
    blank = [k for k, v in os.environ.items() if not v.strip() and _CRED.search(k) and k.lower() not in own]
    for k in blank:
        os.environ.pop(k, None)
    return blank


# ---------- base classes ----------

class BaseProvider:
    """Model resolution, timeouts, validation + one repair retry. Subclasses implement `_structured_once`."""

    name = "base"
    label = "Base"
    capabilities = Capabilities(schema="prompt", images="none", streaming="once")
    default_models: dict[str, str | None] = {"pipeline": None, "ask": None, "fast": None}

    def __init__(self, settings: "Settings"):
        self.settings = settings
        load_dotenv_credentials(settings.model_config.get("env_file") or ".env")
        drop_blank_credentials()

    # -- configuration --
    def model_for(self, task: Task, override: str | None = None) -> str | None:
        if override:
            return override
        s = self.settings
        specific = getattr(s, f"ai_model_{task}", None)
        return specific or s.ai_model or self.legacy_model(task) or self.default_models.get(task)

    def legacy_model(self, task: Task) -> str | None:
        return None

    def timeout(self, timeout: int | None) -> int:
        return timeout or self.settings.ai_timeout_s or self.settings.claude_timeout_s

    def health(self) -> Health:
        return Health(ok=True, detail="ready")

    def describe(self) -> dict:
        h = self.health()
        return {"provider": self.name, "label": self.label, "ok": h.ok, "detail": h.detail, "health": h.as_dict(),
                "capabilities": asdict(self.capabilities),
                "models": {t: self.model_for(t) for t in TASKS}}

    # -- calls --
    def structured(self, prompt: str, schema: dict, *, task: Task, system: str, images: Sequence[Path] = (),
                   timeout: int | None = None, model: str | None = None) -> dict:
        images = [Path(p) for p in images]
        model = self.model_for(task, model)
        reply = self._structured_once(prompt, schema, model=model, system=system, images=images,
                                      timeout=self.timeout(timeout))
        data, problem, text = self._check(reply, schema)
        if problem is None:
            return data
        log.warning("%s returned invalid structured output (%s); retrying once with a repair prompt", self.name, problem)
        reply = self._structured_once(repair_prompt(prompt, text, problem), schema, model=model, system=system,
                                      images=images, timeout=self.timeout(timeout))
        data, problem, _ = self._check(reply, schema)
        if problem is None:
            return data
        raise ProviderError(f"{self.name}: the model's reply didn't match the expected format ({problem}). "
                            "Try a stronger model for this task.", kind="bad_output", provider=self.name)

    @staticmethod
    def _check(reply: dict | str, schema: dict) -> tuple[dict | None, str | None, str]:
        if isinstance(reply, dict):
            text = json.dumps(reply, ensure_ascii=False)
            data = reply
        else:
            text = reply or ""
            try:
                data = extract_json(text)
            except ValueError as e:
                return None, str(e), text
        return data, schema_error(data, schema), text

    def _structured_once(self, prompt: str, schema: dict, *, model: str | None, system: str, images: list[Path],
                         timeout: int) -> dict | str:
        raise NotImplementedError

    def stream(self, prompt: str, *, task: Task, system: str, timeout: int | None = None,
               model: str | None = None) -> Iterator[str]:
        raise NotImplementedError


class CliProvider(BaseProvider):
    """A provider that shells out to an official CLI binary (the user's own login)."""

    bin_setting = ""  # Settings field holding the binary path, e.g. "codex_bin"
    install_hint = ""
    login_hint = ""

    @property
    def bin(self) -> str:
        return getattr(self.settings, self.bin_setting)

    def health(self) -> Health:
        path = shutil.which(self.bin)
        if not path:
            return Health(ok=False, detail=f"`{self.bin}` not found on PATH. {self.install_hint}", binary=None)
        try:
            ok = subprocess.run([self.bin, "--version"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        return Health(ok=ok, detail="ready (sign-in is checked on first use)" if ok else f"`{self.bin} --version` failed",
                      binary=path)

    def run(self, args: list[str], *, cwd: Path, timeout: int, input: str | None = None) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(args, input=input, capture_output=True, text=True, cwd=cwd, timeout=timeout,
                                  stdin=None if input is not None else subprocess.DEVNULL)
        except subprocess.TimeoutExpired as e:
            raise ProviderError(f"{self.name} timed out after {timeout}s (raise AI_TIMEOUT_S if this keeps happening)",
                                kind="timeout", provider=self.name) from e
        except FileNotFoundError as e:
            raise ProviderError(f"The `{self.bin}` CLI was not found. {self.install_hint}", kind="missing_binary",
                                provider=self.name) from e

    def fail(self, done: subprocess.CompletedProcess) -> ProviderError:
        return self.fail_text(f"{done.stderr or ''}\n{done.stdout or ''}")

    def fail_text(self, text: str) -> ProviderError:
        return classify(self.name, text.strip(), login_hint=self.login_hint)


def with_system(system: str, prompt: str) -> str:
    """For CLIs without a system-prompt flag: put the system prompt first, clearly delimited."""
    return f"<instructions>\n{system}\n</instructions>\n\n{prompt}" if system else prompt


def image_note(images: Sequence[Path]) -> str:
    """For providers that attach images: tell the model which attachment is which file name the prompt refers to."""
    if not images:
        return ""
    return "\n\nThe attached images, in order, are: " + ", ".join(p.name for p in images) + "."


def stage_images(images: Sequence[Path], folder: Path) -> list[Path]:
    """Copy images into an isolated working folder (the only thing a CLI's file tools can see). Keeps file names
    (prompts refer to them) unless two collide."""
    out = []
    for i, src in enumerate(images):
        dest = folder / src.name
        if dest.exists():
            dest = folder / f"{i}_{src.name}"
        shutil.copyfile(src, dest)
        out.append(dest)
    return out


def at_refs(images: Sequence[Path]) -> str:
    """`@file` references (Gemini-style CLIs inline these files, images included, into the request)."""
    if not images:
        return ""
    return "\n\nImages for this item: " + " ".join(f"@{p.name}" for p in images)


def envelope_text(stdout: str) -> str | dict:
    """Pull the answer out of a CLI's JSON output: a dict if it carries structured output, else the reply text.
    Handles a single JSON envelope or JSONL events; falls back to the raw stdout."""
    stdout = (stdout or "").strip()
    try:
        objs = [json.loads(stdout)]
    except json.JSONDecodeError:
        objs = []
        for line in stdout.splitlines():
            try:
                objs.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    for obj in reversed([o for o in objs if isinstance(o, dict)]):
        err = obj.get("error")
        if err and not obj.get("response"):
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise ValueError(msg or "error")
        if isinstance(obj.get("structured_output"), dict):
            return obj["structured_output"]
        for key in ("response", "result", "content", "text", "output"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val
        data = obj.get("data") if isinstance(obj.get("data"), dict) else None
        if data and obj.get("type", "").startswith(("assistant.message", "message")):
            if isinstance(data.get("content"), str) and data["content"].strip():
                return data["content"]
    return stdout
