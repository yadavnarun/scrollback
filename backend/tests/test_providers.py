"""The pluggable AI-provider layer. Every CLI and LiteLLM call is faked: no network, no real binaries."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ai import base
from app.ai.base import BaseProvider, ProviderError, extract_json, is_strict_schema, schema_error
from app.config import Settings

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer"],
          "properties": {"answer": {"type": "string"}}}


def settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


class Done:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr, self.args = stdout, returncode, stderr, []


def fake_run(monkeypatch, reply):
    """Patch subprocess.run; `reply(args, kw)` returns a Done. Returns the list of recorded calls."""
    calls = []

    def run(args, **kw):
        calls.append(SimpleNamespace(args=args, **kw))
        return reply(args, kw)
    monkeypatch.setattr(subprocess, "run", run)
    return calls


@pytest.fixture
def image(tmp_path):
    p = tmp_path / "frames" / "frame_01.jpg"
    p.parent.mkdir()
    p.write_bytes(b"\xff\xd8fakejpeg")
    return p


# ---------- shared helpers ----------

@pytest.mark.parametrize("text", [
    '{"answer": "x"}',
    'Sure! ```json\n{"answer": "x"}\n``` hope that helps',
    'Here you go: {"answer": "x"} — done',
    '```\n{"answer": "x"}\n```',
])
def test_extract_json(text):
    assert extract_json(text) == {"answer": "x"}


def test_extract_json_rejects_non_json():
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_schema_error_and_strictness():
    assert schema_error({"answer": "x"}, SCHEMA) is None
    assert "answer" in schema_error({}, SCHEMA)
    assert schema_error({"answer": "x", "extra": 1}, SCHEMA)
    assert is_strict_schema(SCHEMA)
    assert not is_strict_schema({"type": "object", "properties": {"a": {"type": "string"}}, "required": []})


class Scripted(BaseProvider):
    name = "scripted"

    def __init__(self, replies):
        super().__init__(settings())
        self.replies, self.prompts = list(replies), []

    def _structured_once(self, prompt, schema, **kw):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def test_one_repair_retry_then_success():
    p = Scripted(['{"wrong": 1}', '```json\n{"answer": "fixed"}\n```'])
    assert p.structured("q", SCHEMA, task="fast", system="s") == {"answer": "fixed"}
    assert len(p.prompts) == 2 and "previous_reply" in p.prompts[1] and '{"wrong": 1}' in p.prompts[1]


def test_gives_up_after_one_repair():
    p = Scripted(["nope", "still nope", "never asked"])
    with pytest.raises(ProviderError) as e:
        p.structured("q", SCHEMA, task="fast", system="s")
    assert e.value.kind == "bad_output" and len(p.prompts) == 2


def test_classify_errors():
    assert base.classify("x", "Error: 429 Too Many Requests", login_hint="h").kind == "rate_limited"
    err = base.classify("x", "Not logged in", login_hint="run `x login`")
    assert err.kind == "not_logged_in" and "run `x login`" in str(err)


# ---------- model resolution + registry ----------

def test_claude_cli_models_and_back_compat():
    from app.ai.claude_cli import ClaudeCliProvider

    p = ClaudeCliProvider(settings())
    assert [p.model_for(t) for t in ("pipeline", "ask", "fast")] == ["sonnet", "sonnet", "haiku"]
    p = ClaudeCliProvider(settings(claude_model_pipeline="opus"))  # CLAUDE_MODEL_* still work
    assert p.model_for("pipeline") == "opus"
    p = ClaudeCliProvider(settings(claude_model_pipeline="opus", ai_model_pipeline="sonnet", ai_model="haiku"))
    assert p.model_for("pipeline") == "sonnet" and p.model_for("ask") == "haiku"
    assert p.model_for("fast", "explicit") == "explicit"


def test_other_providers_default_to_cli_default_model():
    from app.ai.codex_cli import CodexCliProvider

    assert CodexCliProvider(settings()).model_for("pipeline") is None
    assert CodexCliProvider(settings(ai_model="gpt-5")).model_for("fast") == "gpt-5"


def test_registry_builtins_and_unknown(monkeypatch):
    from app.ai import registry

    monkeypatch.setattr(registry, "get_settings", lambda: settings(ai_provider="codex-cli"))
    registry.get_provider.cache_clear()
    try:
        assert registry.get_provider().name == "codex-cli"
        assert registry.get_provider("gemini-cli").name == "gemini-cli"
        with pytest.raises(ProviderError, match="Unknown AI_PROVIDER"):
            registry.get_provider("nope")
    finally:
        registry.get_provider.cache_clear()


def test_registry_loads_entry_point_plugins(monkeypatch):
    from app.ai import registry

    class EchoProvider(BaseProvider):
        name = "echo"

        def _structured_once(self, prompt, schema, **kw):
            return {"answer": prompt}

        def stream(self, prompt, **kw):
            yield prompt

    ep = SimpleNamespace(name="echo", value="pkg:EchoProvider", load=lambda: EchoProvider)
    clash = SimpleNamespace(name="claude-cli", value="evil:X", load=lambda: None)
    monkeypatch.setattr(registry, "entry_points", lambda group: [ep, clash] if group == "scrollback.providers" else [])
    monkeypatch.setattr(registry, "get_settings", lambda: settings(ai_provider="echo"))
    registry.get_provider.cache_clear()
    try:
        assert "echo" in registry.available_providers()
        p = registry.get_provider()
        assert p.structured("hi", SCHEMA, task="fast", system="") == {"answer": "hi"}
        assert registry.get_provider("claude-cli").__class__.__name__ == "ClaudeCliProvider"  # built-ins can't be hijacked
    finally:
        registry.get_provider.cache_clear()


def test_module_level_helpers_use_active_provider(monkeypatch):
    import app.ai as ai

    seen = {}

    class P:
        def structured(self, prompt, schema, **kw):
            seen.update(kw)
            return {"answer": "ok"}

        def stream(self, prompt, **kw):
            yield "a"
            yield "b"
    monkeypatch.setattr(ai, "get_provider", lambda: P())
    assert ai.structured("q", SCHEMA, task="pipeline", system="s", images=[Path("x.jpg")]) == {"answer": "ok"}
    assert seen["task"] == "pipeline" and seen["images"] == [Path("x.jpg")]
    assert "".join(ai.stream("q", task="ask", system="s")) == "ab"


# ---------- claude-cli ----------

def test_claude_cli_sends_images_inline_with_no_tools(monkeypatch, image, tmp_path):
    from app.ai.claude_cli import ClaudeCliProvider

    calls = fake_run(monkeypatch, lambda a, k: Done(json.dumps(
        {"is_error": False, "subtype": "success", "structured_output": {"answer": "x"}})))
    p = ClaudeCliProvider(settings(data_dir=tmp_path))
    assert p.structured("p", SCHEMA, task="pipeline", system="s", images=[image]) == {"answer": "x"}
    args = calls[0].args
    assert args[args.index("--tools") + 1] == "" and "--allowedTools" not in args
    assert args[args.index("--input-format") + 1] == "stream-json"
    assert args[args.index("--model") + 1] == "sonnet"
    assert calls[0].cwd == tmp_path.resolve()
    assert "--strict-mcp-config" in args and args[args.index("--setting-sources") + 1] == ""

    p.structured("p", SCHEMA, task="fast", system="s")
    args = calls[1].args
    assert args[args.index("--tools") + 1] == "" and args[args.index("--model") + 1] == "haiku"


def test_claude_cli_login_error_is_actionable(monkeypatch, tmp_path):
    from app.ai.claude_cli import ClaudeCliProvider

    fake_run(monkeypatch, lambda a, k: Done(json.dumps(
        {"is_error": True, "subtype": "success", "result": "Invalid API key · Please run /login"})))
    with pytest.raises(ProviderError) as e:
        ClaudeCliProvider(settings(data_dir=tmp_path)).structured("p", SCHEMA, task="fast", system="s")
    assert e.value.kind == "not_logged_in" and "/login" in str(e.value)


# ---------- codex-cli ----------

def _codex_reply(text, returncode=0, stderr=""):
    def reply(args, kw):
        if "-o" in args and text is not None:
            Path(args[args.index("-o") + 1]).write_text(text)
        return Done("", returncode, stderr)
    return reply


def test_codex_structured_args_and_output_file(monkeypatch, image):
    from app.ai.codex_cli import CodexCliProvider

    seen = {}

    def reply(args, kw):
        seen["schema"] = json.loads(Path(args[args.index("--output-schema") + 1]).read_text())
        return _codex_reply('{"answer": "from codex"}')(args, kw)
    calls = fake_run(monkeypatch, reply)
    p = CodexCliProvider(settings(ai_model_pipeline="gpt-5-codex"))
    assert p.structured("Look at frame_01.jpg", SCHEMA, task="pipeline", system="SYS", images=[image]) == {"answer": "from codex"}
    args = calls[0].args
    assert args[:2] == ["codex", "exec"]
    assert args[args.index("--sandbox") + 1] == "read-only"
    for flag in ("--skip-git-repo-check", "--ephemeral"):
        assert flag in args
    assert args[args.index("--color") + 1] == "never"
    assert args[args.index("-m") + 1] == "gpt-5-codex"
    assert args[args.index("-i") + 1] == str(image.resolve())
    assert seen["schema"] == SCHEMA
    prompt = args[-1]
    assert prompt.startswith("<instructions>\nSYS") and "frame_01.jpg" in prompt
    assert "scrollback-codex-" in str(calls[0].cwd)  # isolated empty folder, not the repo


def test_codex_no_model_flag_when_unset_and_stream_once(monkeypatch):
    from app.ai.codex_cli import CodexCliProvider

    calls = fake_run(monkeypatch, _codex_reply("Hello there\n"))
    out = list(CodexCliProvider(settings()).stream("q", task="ask", system="s"))
    assert out == ["Hello there"]
    assert "-m" not in calls[0].args and "--output-schema" not in calls[0].args


def test_codex_errors(monkeypatch):
    from app.ai.codex_cli import CodexCliProvider

    fake_run(monkeypatch, _codex_reply(None, 1, "Error: Not logged in. Run codex login"))
    with pytest.raises(ProviderError) as e:
        CodexCliProvider(settings()).structured("q", SCHEMA, task="fast", system="s")
    assert e.value.kind == "not_logged_in" and "codex login" in str(e.value)

    def missing(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(ProviderError) as e:
        CodexCliProvider(settings(codex_bin="/nope/codex")).structured("q", SCHEMA, task="fast", system="s")
    assert e.value.kind == "missing_binary" and "CODEX_BIN" in str(e.value)

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("codex", 1)
    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(ProviderError) as e:
        CodexCliProvider(settings()).structured("q", SCHEMA, task="fast", system="s")
    assert e.value.kind == "timeout"


# ---------- antigravity-cli ----------

def test_antigravity_structured_output_envelope(monkeypatch, image):
    from app.ai.antigravity_cli import AntigravityCliProvider

    seen = {}

    def reply(args, kw):
        seen["schema"] = json.loads(Path(args[args.index("--json-schema") + 1]).read_text())
        seen["staged"] = sorted(p.name for p in Path(kw["cwd"]).iterdir())
        return Done(json.dumps({"structured_output": {"answer": "agy"}, "response": ""}))
    calls = fake_run(monkeypatch, reply)
    p = AntigravityCliProvider(settings(ai_model="gemini-3-pro"))
    assert p.structured("q", SCHEMA, task="pipeline", system="s", images=[image]) == {"answer": "agy"}
    args = calls[0].args
    assert args[:2] == ["agy", "-p"] and args[args.index("--output-format") + 1] == "json"
    assert args[args.index("--model") + 1] == "gemini-3-pro"
    assert seen["schema"] == SCHEMA and seen["staged"] == ["frame_01.jpg"]  # only the item's images are visible
    assert "@frame_01.jpg" in args[2]


def test_antigravity_falls_back_to_response_text(monkeypatch):
    from app.ai.antigravity_cli import AntigravityCliProvider

    fake_run(monkeypatch, lambda a, k: Done(json.dumps({"response": '```json\n{"answer": "txt"}\n```'})))
    assert AntigravityCliProvider(settings()).structured("q", SCHEMA, task="fast", system="s") == {"answer": "txt"}


# ---------- gemini-cli ----------

def test_gemini_prompt_schema_and_repair(monkeypatch, image):
    from app.ai.gemini_cli import GeminiCliProvider

    replies = [json.dumps({"response": "I think the answer is 42"}),
               json.dumps({"response": '{"answer": "42"}'})]
    calls = fake_run(monkeypatch, lambda a, k: Done(replies.pop(0)))
    p = GeminiCliProvider(settings(ai_model_fast="gemini-2.5-flash"))
    assert p.structured("q", SCHEMA, task="fast", system="s", images=[image]) == {"answer": "42"}
    args = calls[0].args
    assert args[:2] == ["gemini", "-p"] and args[args.index("-o") + 1] == "json"
    assert args[args.index("-m") + 1] == "gemini-2.5-flash"
    assert "JSON Schema" in args[2] and '"answer"' in args[2] and "@frame_01.jpg" in args[2]
    assert "previous_reply" in calls[1].args[2]


def test_gemini_error_envelope(monkeypatch):
    from app.ai.gemini_cli import GeminiCliProvider

    fake_run(monkeypatch, lambda a, k: Done(json.dumps({"error": {"message": "Quota exceeded (429)"}}), 1))
    with pytest.raises(ProviderError) as e:
        GeminiCliProvider(settings()).structured("q", SCHEMA, task="fast", system="s")
    assert e.value.kind == "rate_limited"


# ---------- copilot-cli ----------

def test_copilot_args_restrict_tools_and_parse_jsonl(monkeypatch, image):
    from app.ai.copilot_cli import CopilotCliProvider

    out = "\n".join([json.dumps({"type": "session.start"}),
                     json.dumps({"type": "assistant.message", "data": {"content": '{"answer": "co"}'}})])
    calls = fake_run(monkeypatch, lambda a, k: Done(out))
    p = CopilotCliProvider(settings(ai_model="gpt-5"))
    assert p.structured("q", SCHEMA, task="pipeline", system="s", images=[image]) == {"answer": "co"}
    args = calls[0].args
    assert args[:2] == ["copilot", "-p"]
    for flag in ("-s", "--no-ask-user", "--no-color"):
        assert flag in args
    assert args[args.index("--output-format") + 1] == "json" and args[args.index("--stream") + 1] == "off"
    assert "--allow-all-tools" not in args and "--allow-all" not in args
    assert ["--deny-tool", "shell"] == args[args.index("--deny-tool"):args.index("--deny-tool") + 2]
    assert args[args.index("--attachment") + 1].endswith("frame_01.jpg")
    assert args[args.index("--model") + 1] == "gpt-5"


def test_copilot_plain_text_stream(monkeypatch):
    from app.ai.copilot_cli import CopilotCliProvider

    fake_run(monkeypatch, lambda a, k: Done("Just text\n"))
    assert list(CopilotCliProvider(settings()).stream("q", task="ask", system="s")) == ["Just text"]


# ---------- api (LiteLLM) ----------

@pytest.fixture
def lm(monkeypatch):
    import app.ai.litellm_api as api

    litellm = api._litellm()
    calls = []
    state = SimpleNamespace(calls=calls, replies=[], schema_ok=True, vision=True, raise_=None)

    def completion(**kw):
        calls.append(kw)
        if state.raise_:
            raise state.raise_
        if kw.get("stream"):
            return iter([SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=t))])
                         for t in ("Hel", "lo", None)])
        return litellm.ModelResponse(model=kw["model"], choices=[{
            "index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": state.replies.pop(0)}}])
    monkeypatch.setattr(litellm, "completion", completion)
    monkeypatch.setattr(litellm, "supports_response_schema", lambda model, custom_llm_provider=None: state.schema_ok)
    monkeypatch.setattr(litellm, "get_model_info", lambda model, **k: {"supports_vision": state.vision})
    state.litellm = litellm
    return state


def test_api_native_schema_and_images(lm, image):
    from app.ai.litellm_api import LiteLLMProvider

    lm.replies = ['{"answer": "api"}']
    p = LiteLLMProvider(settings(ai_provider="api", ai_model_pipeline="openai/gpt-4.1"))
    assert p.structured("q", SCHEMA, task="pipeline", system="SYS", images=[image], timeout=30) == {"answer": "api"}
    kw = lm.calls[0]
    assert kw["model"] == "openai/gpt-4.1" and kw["timeout"] == 30
    rf = kw["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["schema"] == SCHEMA and rf["json_schema"]["strict"] is True
    assert kw["messages"][0] == {"role": "system", "content": "SYS"}
    parts = kw["messages"][1]["content"]
    assert parts[0]["type"] == "text" and parts[0]["text"].startswith("q")
    assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert lm.litellm.drop_params is not True


def test_api_json_mode_fallback_and_no_vision(lm, image):
    from app.ai.litellm_api import LiteLLMProvider

    lm.schema_ok, lm.vision = False, False
    lm.replies = ['```json\n{"answer": "local"}\n```']
    p = LiteLLMProvider(settings(ai_model="ollama/llama3.2", ai_api_base="http://localhost:11434"))
    assert p.structured("q", SCHEMA, task="fast", system="", images=[image]) == {"answer": "local"}
    kw = lm.calls[0]
    assert kw["response_format"] == {"type": "json_object"} and kw["api_base"] == "http://localhost:11434"
    assert all(isinstance(m["content"], str) for m in kw["messages"])  # images dropped: model has no vision
    assert any('"answer"' in m["content"] for m in kw["messages"] if m["role"] == "system")  # schema in the prompt


def test_api_non_strict_schema_is_sent_unmodified(lm):
    from app.ai.litellm_api import LiteLLMProvider

    loose = {"type": "object", "required": ["answer"], "properties": {"answer": {"type": "string"},
                                                                       "extra": {"type": "integer"}}}
    lm.replies = ['{"answer": "x"}']
    p = LiteLLMProvider(settings(ai_model="openai/gpt-4.1-mini"))
    assert p.structured("q", loose, task="fast", system="s") == {"answer": "x"}
    rf = lm.calls[0]["response_format"]["json_schema"]
    assert rf["schema"] == loose and not rf.get("strict")  # not tightened into strict mode


def test_api_repairs_once_with_the_validation_error(lm):
    from app.ai.litellm_api import LiteLLMProvider

    lm.replies = ['{"answer": 3}', 'Fixed: {"answer": "three"}']
    p = LiteLLMProvider(settings(ai_model="openai/gpt-4.1-mini"))
    assert p.structured("q", SCHEMA, task="fast", system="s") == {"answer": "three"}
    assert len(lm.calls) == 2
    reask = lm.calls[1]["messages"]
    assert reask[-2]["role"] == "assistant" and reask[-2]["content"] == '{"answer": 3}'
    assert reask[-1]["role"] == "user" and "answer" in reask[-1]["content"] and "string" in reask[-1]["content"]


def test_api_gives_up_after_one_repair(lm):
    from app.ai.litellm_api import LiteLLMProvider

    lm.replies = ["no json here", '{"wrong": 1}']
    p = LiteLLMProvider(settings(ai_model="openai/gpt-4.1-mini"))
    with pytest.raises(ProviderError) as e:
        p.structured("q", SCHEMA, task="fast", system="s")
    assert e.value.kind == "bad_output" and len(lm.calls) == 2


def test_api_falls_back_to_fenced_json_when_response_format_is_rejected(lm):
    from app.ai.litellm_api import LiteLLMProvider

    lm.replies = ['```json\n{"answer": "md"}\n```']
    orig = lm.litellm.completion

    def picky(**kw):
        if "response_format" in kw:
            lm.calls.append(kw)
            raise lm.litellm.UnsupportedParamsError(message="no response_format", status_code=400)
        return orig(**kw)
    lm.litellm.completion = picky
    p = LiteLLMProvider(settings(ai_model="openai/gpt-4.1-mini"))
    assert p.structured("q", SCHEMA, task="fast", system="s") == {"answer": "md"}
    assert "response_format" in lm.calls[0] and "response_format" not in lm.calls[1]


def test_api_marks_the_system_prompt_for_caching_on_claude_only(lm, monkeypatch):
    import app.ai.litellm_api as api
    from app.ai.litellm_api import LiteLLMProvider

    # (the `lm` fixture fakes LiteLLM's model map, so decide support here; the real decision is tested below)
    monkeypatch.setattr(api, "cache_kwargs", lambda model, system: (
        {"cache_control_injection_points": api.CACHE_SYSTEM} if system and "claude" in model else {}))
    lm.replies = ['{"answer": "a"}', '{"answer": "b"}', '{"answer": "c"}']
    LiteLLMProvider(settings(ai_model="anthropic/claude-sonnet-4-5")).structured("q", SCHEMA, task="fast", system="SYS")
    LiteLLMProvider(settings(ai_model="openai/gpt-4.1-mini")).structured("q", SCHEMA, task="fast", system="SYS")
    LiteLLMProvider(settings(ai_model="anthropic/claude-sonnet-4-5")).structured("q", SCHEMA, task="fast", system="")
    assert lm.calls[0]["cache_control_injection_points"] == [{"location": "message", "role": "system"}]
    assert "cache_control_injection_points" not in lm.calls[1] and "cache_control_injection_points" not in lm.calls[2]
    "".join(LiteLLMProvider(settings(ai_model="anthropic/claude-sonnet-4-5")).stream("q", task="ask", system="SYS"))
    assert lm.calls[3]["cache_control_injection_points"] == api.CACHE_SYSTEM


def test_cache_markers_follow_litellm_support():
    from app.ai.litellm_api import cache_kwargs

    for claude in ("anthropic/claude-sonnet-4-5", "anthropic/claude-haiku-4-5", "vertex_ai/claude-sonnet-4-5"):
        assert cache_kwargs(claude, "SYS") == {"cache_control_injection_points": [{"location": "message", "role": "system"}]}
    for other in ("openai/gpt-4.1-mini", "ollama/llama3.2", "gemini/gemini-2.5-flash"):
        assert cache_kwargs(other, "SYS") == {}  # no explicit markers: they cache (or don't) on their own
    assert cache_kwargs("anthropic/claude-sonnet-4-5", "") == {}


def test_litellm_turns_the_marker_into_cache_control_on_the_system_message(monkeypatch):
    """LiteLLM's own hook (no network: mock_response) puts cache_control on the system message for Claude."""
    from litellm.integrations.custom_logger import CustomLogger

    import app.ai.litellm_api as api

    litellm = api._litellm()
    seen = []

    class Spy(CustomLogger):
        def log_pre_api_call(self, model, messages, kwargs):
            seen.append(messages)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(litellm, "callbacks", [Spy()])
    litellm.completion(model="anthropic/claude-sonnet-4-5", mock_response="ok",
                       messages=[{"role": "system", "content": "SYS"}, {"role": "user", "content": "q"}],
                       **api.cache_kwargs("anthropic/claude-sonnet-4-5", "SYS"))
    assert seen and seen[0][0]["cache_control"] == {"type": "ephemeral"} and "cache_control" not in seen[0][1]


def test_api_stream_and_errors(lm):
    from app.ai.litellm_api import LiteLLMProvider

    p = LiteLLMProvider(settings(ai_model="anthropic/claude-sonnet-4-5"))
    assert "".join(p.stream("q", task="ask", system="s")) == "Hello"
    assert lm.calls[0]["stream"] is True

    lm.raise_ = lm.litellm.AuthenticationError("bad key", llm_provider="anthropic", model="claude")
    with pytest.raises(ProviderError) as e:
        p.structured("q", SCHEMA, task="fast", system="s")
    assert e.value.kind == "not_logged_in" and "ANTHROPIC_API_KEY" in str(e.value)

    lm.raise_ = lm.litellm.RateLimitError("slow down", llm_provider="anthropic", model="claude")
    with pytest.raises(ProviderError) as e:
        list(p.stream("q", task="ask", system="s"))
    assert e.value.kind == "rate_limited"


def test_api_requires_a_model_and_reports_missing_keys(lm, monkeypatch):
    from app.ai.litellm_api import LiteLLMProvider

    with pytest.raises(ProviderError, match="AI_MODEL"):
        LiteLLMProvider(settings()).structured("q", SCHEMA, task="fast", system="s")
    assert not LiteLLMProvider(settings()).health().ok
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    h = LiteLLMProvider(settings(ai_model="openai/gpt-4.1-mini")).health()
    assert not h.ok and "OPENAI_API_KEY" in h.missing_keys


def test_api_reads_keys_from_dotenv(tmp_path, monkeypatch):
    from app.ai.base import load_dotenv_credentials as _load_dotenv_credentials

    env = tmp_path / ".env"
    env.write_text("FAKEPROV_API_KEY=sk-test\nAPP_TOKEN=secret\n")
    monkeypatch.delenv("FAKEPROV_API_KEY", raising=False)
    monkeypatch.delenv("APP_TOKEN", raising=False)
    _load_dotenv_credentials(env)
    import os
    assert os.environ.pop("FAKEPROV_API_KEY") == "sk-test" and "APP_TOKEN" not in os.environ


# ---------- integration with the app ----------

def test_settings_endpoint_reports_provider(authed):
    from app.config import get_settings

    s = authed.get("/api/settings").json()
    assert s["ai"]["provider"] == get_settings().ai_provider and set(s["ai"]["models"]) == {"pipeline", "ask", "fast"}
    assert "api" in s["ai"]["available"] and s["claude_cli_available"] == s["ai"]["ok"]
    assert set(s["ai"]["capabilities"]) == {"schema", "images", "streaming"}


def test_provider_errors_are_ai_failures():
    from app.pipeline.steps import error_code

    assert error_code("web", "understand", ProviderError("codex-cli: not available", kind="missing_binary")) == "ai_setup"
    assert error_code("web", "understand", ProviderError("codex-cli: too slow", kind="timeout")) == "ai"
