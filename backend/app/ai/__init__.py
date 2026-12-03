"""Pluggable AI layer. Callers use `structured()` / `stream()`; the provider is chosen by AI_PROVIDER.

See docs/providers.md for configuring each provider and writing a plugin.
"""
from collections.abc import Iterator, Sequence
from pathlib import Path

from app.ai.base import Capabilities, Health, Provider, ProviderError, Task
from app.ai.registry import available_providers, get_provider

__all__ = ["Capabilities", "Health", "Provider", "ProviderError", "Task", "available_providers", "get_provider",
           "structured", "stream"]


def structured(prompt: str, schema: dict, *, task: Task, system: str, images: Sequence[Path] = (),
               timeout: int | None = None, model: str | None = None) -> dict:
    """A dict matching `schema`, from the active provider. `model` overrides the task's configured model."""
    return get_provider().structured(prompt, schema, task=task, system=system, images=images, timeout=timeout,
                                     model=model)


def stream(prompt: str, *, task: Task, system: str, timeout: int | None = None,
           model: str | None = None) -> Iterator[str]:
    """Answer text from the active provider, in chunks as they arrive (or one chunk, depending on the provider)."""
    yield from get_provider().stream(prompt, task=task, system=system, timeout=timeout, model=model)
