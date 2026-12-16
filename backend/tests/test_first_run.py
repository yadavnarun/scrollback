"""First run for a stranger: an empty API key isn't "Ready", AI set-up failures say so, Docker gets Docker words, and
the owner can test the AI from Settings. Every provider is faked: no AI, no network."""
from types import SimpleNamespace

import pytest

from app.ai import base
from app.ai.base import ProviderError, plain_message
from app.config import Settings


def settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


@pytest.fixture
def native(monkeypatch):
    monkeypatch.delenv("SCROLLBACK_DEPLOYMENT", raising=False)
    monkeypatch.delenv("BACKUPS", raising=False)


@pytest.fixture
def docker(monkeypatch):
    monkeypatch.setenv("SCROLLBACK_DEPLOYMENT", "docker")


# ---------- B1: an empty key is a missing key ----------

def test_empty_api_key_is_missing_not_ready(monkeypatch, native):
    from app.ai.litellm_api import LiteLLMProvider

    monkeypatch.setenv("OPENAI_API_KEY", "")  # what `OPENAI_API_KEY=` in a copied .env.example becomes
    h = LiteLLMProvider(settings(ai_provider="api", ai_model="openai/gpt-4.1-mini")).health()
    assert not h.ok and h.missing_keys == ["OPENAI_API_KEY"]
    assert "backend/.env" in h.detail


def test_set_api_key_is_ready(monkeypatch):
    from app.ai.litellm_api import LiteLLMProvider

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert LiteLLMProvider(settings(ai_provider="api", ai_model="openai/gpt-4.1-mini")).health().ok


def test_api_base_counts_as_configured_for_ollama(monkeypatch):
    from app.ai.litellm_api import LiteLLMProvider

    monkeypatch.delenv("OLLAMA_API_BASE", raising=False)
    h = LiteLLMProvider(settings(ai_provider="api", ai_model="ollama/qwen2.5vl",
                                 ai_api_base="http://host.docker.internal:11434")).health()
    assert h.ok, h.detail


def test_blank_credentials_are_dropped_but_app_settings_kept(monkeypatch):
    monkeypatch.setenv("FAKEPROV_API_KEY", " ")
    monkeypatch.setenv("APP_TOKEN", "")
    assert "FAKEPROV_API_KEY" in base.drop_blank_credentials()
    import os
    assert "FAKEPROV_API_KEY" not in os.environ and os.environ.get("APP_TOKEN") == ""


def test_api_key_rejection_has_its_own_plain_message():
    e = ProviderError("api: the API key is missing", kind="not_logged_in", provider="api")
    assert plain_message(e, "process this item") == (
        "Your AI provider rejected the API key (or none is set), so it couldn't process this item. See Settings › AI.")
    cli = ProviderError("claude-cli: not signed in", kind="not_logged_in", provider="claude-cli")
    assert "isn't signed in" in plain_message(cli)


@pytest.mark.parametrize("kind,code", [("not_logged_in", "ai_setup"), ("config", "ai_setup"),
                                       ("missing_binary", "ai_setup"), ("rate_limited", "ai"), ("timeout", "ai"),
                                       ("bad_output", "ai"), ("error", "ai")])
def test_ai_setup_failures_get_their_own_code(kind, code):
    from app.pipeline.steps import error_code

    assert error_code("instagram", "understand", ProviderError("x", kind=kind, provider="api")) == code


# ---------- F1: deployment ----------

def test_deployment_detection(monkeypatch, native):
    assert base.deployment() == "native" and base.env_file_hint() == "backend/.env"
    monkeypatch.setenv("BACKUPS", "external")  # set by the image
    assert base.deployment() == "docker"
    monkeypatch.setenv("SCROLLBACK_DEPLOYMENT", "native")
    assert base.deployment() == "native"
    monkeypatch.setenv("SCROLLBACK_DEPLOYMENT", "docker")
    assert "docker-compose.yml" in base.env_file_hint()


def test_docker_hints_name_the_docker_env_file(monkeypatch, docker):
    from app.ai.litellm_api import LiteLLMProvider

    h = LiteLLMProvider(settings(ai_provider="api")).health()
    assert not h.ok and "docker-compose.yml" in h.detail and "backend/.env" not in h.detail


def test_settings_reports_deployment(authed, monkeypatch, docker):
    assert authed.get("/api/settings").json()["deployment"] == "docker"
    monkeypatch.setenv("SCROLLBACK_DEPLOYMENT", "native")
    assert authed.get("/api/settings").json()["deployment"] == "native"


# ---------- no provider set anywhere in Docker → api ----------

def test_docker_defaults_to_api_only_when_no_provider_is_set(docker):
    from app.ai.registry import active_provider_name

    assert active_provider_name(settings()) == "api"
    assert active_provider_name(settings(ai_provider="claude-cli")) == "claude-cli"  # chosen explicitly: kept
    assert active_provider_name(settings(ai_provider="codex-cli")) == "codex-cli"


def test_native_default_is_still_claude_cli(native):
    from app.ai.registry import active_provider_name

    assert active_provider_name(settings()) == "claude-cli"


def test_startup_check_flags_missing_ai(monkeypatch, docker):
    from app.ai.setup_check import problem

    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert "OPENAI_API_KEY" in problem(settings(ai_model="openai/gpt-4.1-mini"))
    assert "AI_MODEL" in problem(settings())
    assert "CLIs aren't in the Docker image" in problem(settings(ai_provider="claude-cli"))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert problem(settings(ai_model="openai/gpt-4.1-mini")) is None
    assert problem(settings(ai_model="ollama/qwen2.5vl")) is None  # local: no key needed


# ---------- F3: POST /api/settings/ai/test ----------

class FakeProvider:
    name, label = "api", "API (LiteLLM)"

    def __init__(self, error: Exception | None = None):
        self.error, self.calls = error, []

    def structured(self, prompt, schema, *, task, system, images=(), timeout=None, model=None):
        self.calls.append(SimpleNamespace(task=task, timeout=timeout, schema=schema))
        if self.error:
            raise self.error
        return {"reply": "ok"}

    def model_for(self, task, override=None):
        return "openai/gpt-4.1-mini"


@pytest.fixture
def fake_provider(monkeypatch):
    import app.ai as ai

    holder = SimpleNamespace(p=FakeProvider())
    monkeypatch.setattr(ai, "get_provider", lambda name=None: holder.p)
    return holder


def test_ai_test_ok_uses_the_fast_model(authed, fake_provider):
    r = authed.post("/api/settings/ai/test")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and "openai/gpt-4.1-mini" in body["message"]
    assert fake_provider.p.calls[0].task == "fast" and fake_provider.p.calls[0].timeout <= 60


def test_ai_test_failure_is_plain_words(authed, fake_provider):
    fake_provider.p = FakeProvider(ProviderError("api: key rejected (401 …)", kind="not_logged_in", provider="api"))
    body = authed.post("/api/settings/ai/test").json()
    assert body["ok"] is False and body["kind"] == "not_logged_in"
    assert body["message"].startswith("Your AI provider rejected the API key") and "401" in body["detail"]


def test_ai_test_survives_a_broken_provider(authed, fake_provider):
    fake_provider.p = FakeProvider(RuntimeError("plugin exploded"))
    body = authed.post("/api/settings/ai/test").json()
    assert body["ok"] is False and "plugin exploded" in body["detail"]


def test_ai_test_is_owner_only(member, fake_provider):
    _, bob = member("Bob")
    assert bob.post("/api/settings/ai/test").status_code == 403
    assert fake_provider.p.calls == []
