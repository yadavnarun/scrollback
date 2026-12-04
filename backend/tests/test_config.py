"""scrollback.yaml: precedence (defaults < YAML < .env < environment), legacy keys, validation, hot reload, schema."""
import json
import os
import time
from pathlib import Path

import pytest

from app.config import ConfigError, Settings, config_schema, get_settings, last_reload_error, load_settings

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """Point SCROLLBACK_CONFIG at a temp file; returns a writer. Settings are reloaded around the test."""
    path = tmp_path / "scrollback.yaml"
    monkeypatch.setenv("SCROLLBACK_CONFIG", str(path))
    for k in list(os.environ):  # a developer's shell must not leak in
        if k.lower() in Settings.legacy_names() or k.split("__")[0].lower() in ("ai", "pipeline", "recall", "search"):
            monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()

    def write(text: str) -> Path:
        path.write_text(text)
        st = path.stat()  # make sure the mtime moves even within one clock tick
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
        return path
    yield write
    get_settings.cache_clear()


def settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_defaults_without_a_file(cfg):
    s = settings()
    assert s.ai.provider == "claude-cli" and s.pipeline.step("visual").max_keyframes == 10
    assert s.pipeline.step("verify").mode == "check+rewrite" and s.recall.daily_limit == 5
    assert s.digest.weekday == "monday" and s.source_enabled("instagram")
    assert set(s.pipeline.steps) == {"fetch", "media", "visual", "transcribe", "craft", "understand", "verify", "index"}


def test_yaml_beats_defaults_and_env_beats_yaml(cfg, monkeypatch, tmp_path):
    cfg("ai:\n  provider: codex-cli\npipeline:\n  steps:\n    visual: {max_keyframes: 4}\nrecall:\n  daily_limit: 9\n")
    s = settings()
    assert (s.ai.provider, s.pipeline.step("visual").max_keyframes, s.recall.daily_limit) == ("codex-cli", 4, 9)
    env = tmp_path / ".env"
    env.write_text("RECALL__DAILY_LIMIT=11\nMAX_KEYFRAMES=5\n")
    s = Settings(_env_file=env)
    assert (s.recall.daily_limit, s.pipeline.step("visual").max_keyframes) == (11, 5)  # .env beats YAML
    monkeypatch.setenv("RECALL__DAILY_LIMIT", "12")
    monkeypatch.setenv("PIPELINE__STEPS__VISUAL__MAX_KEYFRAMES", "3")
    s = Settings(_env_file=env)
    assert (s.recall.daily_limit, s.pipeline.step("visual").max_keyframes) == (12, 3)  # environment beats .env
    assert s.ai.provider == "codex-cli"  # untouched values still come from YAML


def test_legacy_flat_variables_still_work(cfg, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "api")
    monkeypatch.setenv("AI_MODEL_FAST", "openai/gpt-4.1-mini")
    monkeypatch.setenv("OCR_LANGUAGES", "en,ta")
    monkeypatch.setenv("CLAUDE_TIMEOUT_S", "100")
    monkeypatch.setenv("AI_TIMEOUT_S", "200")
    monkeypatch.setenv("SEARCH_MAX_DISTANCE", "0.4")
    monkeypatch.setenv("WHISPER_MODEL", "mlx-community/whisper-small")
    s = settings()
    assert s.ai.provider == "api" and s.ai.models.fast == "openai/gpt-4.1-mini"
    assert s.pipeline.step("visual").ocr_languages == ["en", "ta"]
    assert s.ai.timeout_s == 200  # AI_TIMEOUT_S beats CLAUDE_TIMEOUT_S
    assert s.search.max_distance == 0.4 and s.search_max_distance == 0.4
    assert s.whisper_model == "mlx-community/whisper-small"
    monkeypatch.setenv("OCR_LANGUAGES", '["hi"]')  # the JSON form of earlier versions
    assert settings().ocr_languages == ["hi"]


def test_legacy_kwargs_and_attributes(cfg):
    s = settings(ai_provider="codex-cli", ai_model="gpt-5", max_keyframes=3, long_video_s=60)
    assert (s.ai.provider, s.ai_model, s.max_keyframes, s.long_video_s) == ("codex-cli", "gpt-5", 3, 60)
    s.related_max_distance = 0.5  # tests and plugins set the old names
    assert s.search.related_max_distance == 0.5
    s.max_keyframes = 7
    assert s.pipeline.step("visual").max_keyframes == 7


@pytest.mark.parametrize("text, needle", [
    ("pipeline:\n  steps:\n    visal: {}\n", "pipeline.steps.visal: unknown key"),
    ("pipeline:\n  steps:\n    visual: {max_keyframs: 3}\n", "pipeline.steps.visual.max_keyframs: unknown key"),
    ("pipeline:\n  steps:\n    visual: {max_keyframes: lots}\n", "pipeline.steps.visual.max_keyframes"),
    ("pipeline:\n  steps:\n    fetch: {enabled: false}\n", "pipeline.steps.fetch.enabled: the fetch step can't be turned off"),
    ("pipeline:\n  per_source:\n    web: {skip: [nope]}\n", "pipeline.per_source.web.skip.0"),
    ("pipeline:\n  per_source:\n    myspace: {skip: [craft]}\n", "pipeline.per_source.myspace: unknown key"),
    ("pipeline:\n  steps:\n    verify: {mode: sometimes}\n", "pipeline.steps.verify.mode"),
    ("sources:\n  vimeo: {enabled: false}\n", "sources.vimeo: unknown key"),
    ("digest:\n  weekday: funday\n", "digest.weekday"),
    ("recall:\n  daily_limit: 0\n", "recall.daily_limit"),
    ("app_token: hunter2\n", "app_token: not allowed here"),
    ("colour: red\n", "colour: unknown key"),
    ("ai: [1, 2\n", "not valid YAML (line"),
    ("- a\n- b\n", "top level must be a mapping"),
])
def test_invalid_config_is_a_clear_error_naming_the_key(cfg, text, needle):
    cfg(text)
    with pytest.raises(ConfigError) as e:
        load_settings()
    assert needle in str(e.value) and "scrollback.yaml" in str(e.value)


def test_invalid_environment_value_names_the_key(cfg, monkeypatch):
    monkeypatch.setenv("PIPELINE__STEPS__VISUAL__MAX_KEYFRAMES", "0")
    with pytest.raises(ConfigError, match="pipeline.steps.visual.max_keyframes"):
        load_settings()


def test_hot_reload_on_file_change_and_last_good_kept(cfg):
    cfg("recall:\n  daily_limit: 6\n")
    first = get_settings()
    assert first.recall.daily_limit == 6 and get_settings() is first  # cached while the file is unchanged
    cfg("recall:\n  daily_limit: 8\n")
    assert get_settings().recall.daily_limit == 8
    good = get_settings()
    cfg("recall:\n  daily_limit: nope\n")
    assert get_settings() is good and "recall.daily_limit" in last_reload_error()  # broken edit: keep the last good
    cfg("recall:\n  daily_limit: 3\n")
    assert get_settings().recall.daily_limit == 3 and last_reload_error() is None


def test_first_load_of_a_broken_file_fails(cfg):
    cfg("pipeline:\n  stepz: {}\n")
    with pytest.raises(ConfigError, match="pipeline.stepz: unknown key"):
        get_settings()


def test_committed_schema_is_up_to_date():
    committed = json.loads((BACKEND / "scrollback.schema.json").read_text())
    assert committed == config_schema(), "run: cd backend && uv run python -m app.config schema > scrollback.schema.json"


def test_example_file_is_valid_and_documents_the_defaults(cfg):
    from app.config import effective_config, read_yaml, validate_file_data

    example = (BACKEND / "scrollback.example.yaml").read_text()
    assert example.startswith("# yaml-language-server: $schema=./scrollback.schema.json")
    defaults = effective_config(settings())
    path = cfg(example)
    validate_file_data(read_yaml(path))
    assert effective_config(settings()) == defaults


def test_example_mentions_every_option():
    from app.config import _flatten, effective_config

    example = (BACKEND / "scrollback.example.yaml").read_text()
    for path in _flatten(effective_config(settings())):
        assert path.split(".")[-1] + ":" in example, path


def test_value_origins(cfg, monkeypatch):
    from app.config import value_origins

    cfg("recall:\n  daily_limit: 6\n")
    monkeypatch.setenv("MAX_KEYFRAMES", "4")
    get_settings.cache_clear()
    o = value_origins(get_settings())
    assert o["recall.daily_limit"] == {"source": "yaml"}
    assert o["pipeline.steps.visual.max_keyframes"] == {"source": "env", "var": "MAX_KEYFRAMES"}
    assert o["digest.weekday"] == {"source": "default"}


def test_get_settings_returns_a_new_object_only_when_the_file_changes(cfg):
    cfg("recall:\n  daily_limit: 6\n")
    a = get_settings()
    time.sleep(0.01)
    assert get_settings() is a
