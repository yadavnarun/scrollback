"""A cheap "is any AI configured?" check for start-up (`python -m app.ai.setup_check`, run by the Docker entrypoint).

No network and no LiteLLM import (that takes seconds): it reads the settings and the environment only, and prints a
loud warning when saves are bound to fail at the AI step. It never fails the start-up.
"""
from __future__ import annotations

import os
import sys

# model prefix -> the variables any one of which is enough (LiteLLM's names)
KEYS: dict[str, tuple[str, ...]] = {
    "openai": ("OPENAI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "azure": ("AZURE_API_KEY", "AZURE_AD_TOKEN"),
    "azure_ai": ("AZURE_AI_API_KEY",),
    "github": ("GITHUB_API_KEY",),
    "groq": ("GROQ_API_KEY",),
    "mistral": ("MISTRAL_API_KEY",),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "openrouter": ("OPENROUTER_API_KEY",),
    "xai": ("XAI_API_KEY",),
    "together_ai": ("TOGETHERAI_API_KEY", "TOGETHER_AI_API_KEY"),
}
NO_KEY = ("ollama", "ollama_chat", "lm_studio", "hosted_vllm")  # local servers: no key needed


def _set(name: str) -> bool:
    return bool(os.environ.get(name, "").strip())


def problem(settings=None) -> str | None:
    """Why no save could be understood with this configuration, or None when it looks usable."""
    from app.ai.base import deployment
    from app.ai.registry import BUILTINS, active_provider_name
    from app.config import get_settings

    settings = settings or get_settings()
    provider = active_provider_name(settings)
    if provider != "api":
        if deployment() == "docker" and provider in BUILTINS:
            return (f"AI_PROVIDER is {provider}, but the provider CLIs aren't in the Docker image. "
                    "Set AI_PROVIDER=api with an API key (or Ollama) in .env.")
        return None  # a CLI or a plugin: its own health check (Settings › AI) says more
    models = {m for m in (getattr(settings, f"ai_model_{t}", None) or settings.ai_model for t in ("pipeline", "ask", "fast")) if m}
    if not models:
        return "No AI model is set. Set AI_MODEL (e.g. openai/gpt-4.1-mini) and its API key in .env."
    missing = []
    for m in sorted(models):
        prefix = m.split("/", 1)[0].lower() if "/" in m else "openai"
        if prefix in NO_KEY or settings.ai_api_base:
            continue
        names = KEYS.get(prefix)
        if names is None:  # a backend we don't know: accept any key-looking variable
            if not any(k.endswith(("_API_KEY", "_TOKEN")) and _set(k) for k in os.environ):
                missing.append(f"an API key for {m}")
        elif not any(_set(k) for k in names):
            missing.append(names[0])
    if missing:
        return f"No API key for the AI: {', '.join(dict.fromkeys(missing))} is empty or unset."
    return None


def main() -> int:
    try:
        why = problem()
    except Exception as e:  # noqa: BLE001 — a config problem is reported elsewhere; never block start-up here
        print(f"(skipped the AI set-up check: {e})", file=sys.stderr)
        return 0
    if why:
        from app.ai.base import deployment, env_file_hint

        restart = "docker compose up -d" if deployment() == "docker" else "deploy/scrollback restart"
        bar = "!" * 78
        print(f"\n{bar}\n  Scrollback has no working AI, so saves will fail at the AI step.\n  {why}\n"
              f"  Edit {env_file_hint()}, then run: {restart}\n"
              f"  Settings > AI in the app shows the status.\n{bar}\n", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
