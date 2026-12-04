"""Which AI providers exist and which one is active.

Built-ins are listed below. Third-party providers plug in through the `scrollback.providers` entry-point group: a
package declares

    [project.entry-points."scrollback.providers"]
    my-llm = "scrollback_provider_myllm:MyProvider"

where the target is a class (or factory) called with the app `Settings` and returning an object that satisfies
`app.ai.base.Provider`. Then `AI_PROVIDER=my-llm` in backend/.env selects it. Built-in names can't be overridden.
"""
from __future__ import annotations

import importlib
import logging
import threading
from importlib.metadata import entry_points
from typing import Callable

from app.ai.base import Provider, ProviderError
from app.config import get_settings

log = logging.getLogger("scrollback.ai")
ENTRY_POINT_GROUP = "scrollback.providers"

BUILTINS: dict[str, str] = {
    "claude-cli": "app.ai.claude_cli:ClaudeCliProvider",
    "codex-cli": "app.ai.codex_cli:CodexCliProvider",
    "antigravity-cli": "app.ai.antigravity_cli:AntigravityCliProvider",
    "gemini-cli": "app.ai.gemini_cli:GeminiCliProvider",
    "copilot-cli": "app.ai.copilot_cli:CopilotCliProvider",
    "api": "app.ai.litellm_api:LiteLLMProvider",
}


def _import(target: str) -> Callable:
    mod, _, attr = target.partition(":")
    obj = importlib.import_module(mod)
    for part in attr.split("."):
        obj = getattr(obj, part)
    return obj


def plugin_entry_points() -> dict[str, object]:
    out = {}
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        if ep.name in BUILTINS:
            log.warning("ignoring plugin provider %r (%s): name clashes with a built-in", ep.name, ep.value)
            continue
        out[ep.name] = ep
    return out


def available_providers() -> list[str]:
    return list(BUILTINS) + sorted(plugin_entry_points())


def load_provider_factory(name: str) -> Callable:
    if name in BUILTINS:
        return _import(BUILTINS[name])
    ep = plugin_entry_points().get(name)
    if ep is None:
        raise ProviderError(f"Unknown AI_PROVIDER {name!r}. Choose one of: {', '.join(available_providers())} "
                            "(or install a scrollback provider plugin).", kind="config", provider=name)
    return ep.load()


_providers: dict[str, tuple[object, Provider]] = {}
_providers_lock = threading.Lock()


def get_provider(name: str | None = None) -> Provider:
    """The active provider (ai.provider / AI_PROVIDER, default claude-cli). Cached until the settings change (an
    edited scrollback.yaml gives a new Settings object), so switching provider or models needs no restart."""
    settings = get_settings()
    name = (name or settings.ai_provider or "claude-cli").strip().lower()
    with _providers_lock:
        hit = _providers.get(name)
        if hit is not None and hit[0] is settings:
            return hit[1]
    provider = load_provider_factory(name)(settings)
    if not isinstance(provider, Provider):
        raise ProviderError(f"Provider {name!r} doesn't implement the Provider interface (app.ai.base.Provider)",
                            kind="config", provider=name)
    with _providers_lock:
        _providers[name] = (settings, provider)
    return provider


get_provider.cache_clear = _providers.clear  # type: ignore[attr-defined]
