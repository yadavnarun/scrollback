"""Pipeline steps as plugins: ordering, per-item step lists from the config, entry-point steps."""
from types import SimpleNamespace

import pytest
from pydantic import Field

from app.config import ConfigError, Settings, get_settings, load_settings
from app.models import Reel
from app.pipeline import registry
from app.pipeline.registry import StepOptions, configured_steps
from app.pipeline.steps import STEP_ORDER, process_reel
from tests.fakes import FakeAnalyzer, make_deps


def names(steps):
    return [s.name for s in steps]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    path = tmp_path / "scrollback.yaml"
    monkeypatch.setenv("SCROLLBACK_CONFIG", str(path))
    get_settings.cache_clear()

    def write(text):
        path.write_text(text)
        get_settings.cache_clear()
        return get_settings()
    yield write
    get_settings.cache_clear()


class Summarise:
    """A plugin step: runs after understand and before verify, with its own options."""
    name = "tldr"
    label = "TL;DR"
    after = ("understand",)
    before = ("verify",)

    class Options(StepOptions):
        words: int = Field(12, ge=1)

    def __init__(self):
        self.seen = []

    def applies_to(self, item, options):
        return item.kind != "image"

    def run(self, ctx):
        self.seen.append((ctx.item.id, ctx.options.words))
        ctx.item.features = {**(ctx.item.features or {}), "tldr": (ctx.item.title or "")[: ctx.options.words]}


class Loop1:
    name, after = "loop_a", ("loop_b",)

    def run(self, ctx):
        pass


class Loop2:
    name, after = "loop_b", ("loop_a",)

    def run(self, ctx):
        pass


@pytest.fixture
def plugins(monkeypatch):
    step = Summarise()
    eps = [SimpleNamespace(name="tldr", value="pkg:step", load=lambda: step),
           SimpleNamespace(name="clash", value="pkg:X", load=lambda: type("X", (), {"name": "index", "run": lambda s, c: None})),
           SimpleNamespace(name="badname", value="pkg:Y", load=lambda: type("Y", (), {"name": "Not OK!", "run": lambda s, c: None})),
           SimpleNamespace(name="broken", value="pkg:Z", load=lambda: (_ for _ in ()).throw(ImportError("nope"))),
           SimpleNamespace(name="loop_a", value="pkg:A", load=lambda: Loop1),
           SimpleNamespace(name="loop_b", value="pkg:B", load=lambda: Loop2)]
    monkeypatch.setattr(registry, "entry_points", lambda group: eps if group == "scrollback.steps" else [])
    registry.cache_clear()
    get_settings.cache_clear()
    yield step
    registry.cache_clear()
    get_settings.cache_clear()


def test_builtin_order():
    assert names(registry.all_steps()) == STEP_ORDER == ["fetch", "media", "visual", "transcribe", "craft",
                                                         "understand", "verify", "index"]


def test_configured_steps_follow_enabled_flags_skips_and_requires(cfg):
    s = cfg("pipeline:\n  steps:\n    craft: {enabled: false}\n  per_source:\n    web: {skip: [transcribe, media]}\n")
    assert names(configured_steps("instagram", s)) == ["fetch", "media", "visual", "transcribe", "understand", "verify", "index"]
    assert names(configured_steps("web", s)) == ["fetch", "visual", "understand", "verify", "index"]
    s = cfg("pipeline:\n  steps:\n    understand: {enabled: false}\n")
    assert "verify" not in names(configured_steps("youtube", s))  # verify requires understand


def test_plugin_steps_are_ordered_validated_and_configurable(plugins, cfg):
    assert names(registry.all_steps()) == ["fetch", "media", "visual", "transcribe", "craft", "understand", "tldr",
                                           "verify", "index"]  # clash, bad name, broken and the cycle are dropped
    s = cfg("pipeline:\n  steps:\n    tldr: {words: 5}\n")
    assert s.pipeline.step("tldr").words == 5
    with pytest.raises(ConfigError, match="pipeline.steps.tldr.wrods: unknown key"):
        cfg("pipeline:\n  steps:\n    tldr: {wrods: 5}\n")
    schema = __import__("app.config", fromlist=["config_schema"]).config_schema()
    assert "tldr" in schema["$defs"]["PipelineSteps"]["properties"]


def test_plugin_step_runs_in_the_pipeline(plugins, cfg, db_session, tmp_path):
    cfg("pipeline:\n  steps:\n    tldr: {words: 4}\n")
    r = Reel(source_key="PLG", url="https://www.instagram.com/reel/PLG/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, make_deps(tmp_path))
    db_session.refresh(r)
    assert r.status == "ready" and plugins.seen == [(r.id, 4)] and r.features["tldr"] == r.title[:4]


def test_disabled_steps_dont_run_and_resume_skips_past_them(cfg, db_session, tmp_path):
    cfg("pipeline:\n  steps:\n    transcribe: {enabled: false}\n")
    deps = make_deps(tmp_path)
    r = Reel(source_key="DIS", url="https://www.instagram.com/reel/DIS/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and deps.transcriber.calls == 0 and deps.analyzer.calls == 1
    # an item that was interrupted at a step that's now off resumes at the next planned step
    r.status, r.current_step, r.processed_at = "queued", "transcribe", None
    db_session.flush()
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and deps.fetchers["instagram"].calls == 1 and deps.analyzer.calls == 2


def test_verify_check_mode_never_rewrites(cfg, db_session, tmp_path):
    from app.pipeline.verify import InsightCheck, QualityCheck

    class Checker:
        calls = 0

        def check(self, *, sources, notes):
            Checker.calls += 1
            return QualityCheck(insights=[InsightCheck(index=0, supported="no", specific="yes", issue="made up")],
                                title_ok=True, summary_ok=True, tags_ok=True, score=10, critique="bad")
    cfg("pipeline:\n  steps:\n    verify: {mode: check}\n")
    analyzer = FakeAnalyzer()
    deps = make_deps(tmp_path, analyzer=analyzer, verifier=Checker())
    r = Reel(source_key="VCM", url="https://www.instagram.com/reel/VCM/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert analyzer.calls == 1 and Checker.calls == 1 and r.features["quality"]["retried"] is False
    cfg("pipeline:\n  steps:\n    verify: {mode: 'off'}\n")
    r.status, r.current_step = "queued", "understand"
    db_session.flush()
    process_reel(db_session, r.id, deps)
    assert Checker.calls == 1  # mode off: the step doesn't apply


def test_understand_options_reach_the_prompt(cfg):
    from app.pipeline.understand import build_prompt

    cfg("pipeline:\n  steps:\n    understand: {max_key_points: 5, max_key_points_long: 9, long_chars: 500}\n")
    base = dict(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="", existing_topics=[])
    assert "insights: 1-5 discrete" in build_prompt(**base)
    assert "insights: 1-9 discrete" in build_prompt(**{**base, "body_text": "x" * 600})


def test_disabled_source_is_refused(cfg, authed):
    cfg("sources:\n  reddit: {enabled: false}\n")
    r = authed.post("/api/reels", json={"text": "https://www.reddit.com/r/x/comments/abc123/t/"})
    assert r.status_code == 422 and "sources.reddit.enabled" in r.json()["detail"]


def test_item_api_lists_its_steps(cfg, authed, db_session):
    cfg("pipeline:\n  per_source:\n    web: {skip: [craft]}\n")
    r = authed.post("/api/reels", json={"text": "https://example.com/an-article"})
    rid = r.json()["id"]
    item = authed.get(f"/api/reels/{rid}").json()
    assert item["steps"] == ["fetch", "media", "visual", "transcribe", "understand", "verify", "index"]


def test_unknown_reprocess_step_rejected(db_session):
    from app.pipeline.steps import reprocess_all

    with pytest.raises(ValueError):
        reprocess_all(db_session, "nope")
    assert Settings  # imported for type use elsewhere
    assert load_settings
