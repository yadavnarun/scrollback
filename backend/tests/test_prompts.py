"""Prompts are Jinja2 templates in app/prompts, overridable from prompts.dir."""
import pytest
from jinja2 import UndefinedError

from app import prompts
from app.config import get_settings


@pytest.fixture
def override(tmp_path, monkeypatch):
    conf = tmp_path / "scrollback.yaml"
    (tmp_path / "my-prompts").mkdir()
    conf.write_text("prompts:\n  dir: my-prompts\n")  # relative to the config file
    monkeypatch.setenv("SCROLLBACK_CONFIG", str(conf))
    get_settings.cache_clear()
    yield tmp_path / "my-prompts"
    get_settings.cache_clear()


def test_every_template_is_catalogued():
    files = {p.stem for p in prompts.BUILTIN_DIR.glob("*.j2")}
    assert files == set(prompts.TEMPLATES)


def test_builtin_render():
    assert prompts.render("translate_query", query="kya hai") .endswith("\n\nkya hai")
    assert prompts.render("connect_system") == "You connect ideas in a personal library."


def test_override_replaces_one_template_and_includes_follow(override):
    (override / "understand_instructions.j2").write_text("Only {{ max_key_points }} points, please.\n")
    from app.pipeline.understand import build_prompt

    p = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                     existing_topics=[])
    assert p.startswith("Only 8 points, please.") and "<ocr_text>" in p  # understand.j2 itself is still built-in
    cat = {t["name"]: t for t in prompts.catalog()}
    assert cat["understand_instructions"]["customized"] and not cat["understand"]["customized"]
    assert cat["understand_instructions"]["path"].startswith(str(override))


def test_override_is_picked_up_without_restart(override):
    f = override / "tidy_system.j2"
    f.write_text("v1")
    assert prompts.render("tidy_system") == "v1"
    import os

    f.write_text("v2")
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    assert prompts.render("tidy_system") == "v2"


def test_misspelt_variable_is_an_error(override):
    (override / "connect.j2").write_text("{{ itme.title }}")
    with pytest.raises(UndefinedError):
        prompts.render("connect", item={"title": "x"}, neighbours=[])
