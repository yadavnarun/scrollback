"""GET/PUT /api/config: effective config + schema + sources of values; edits written to scrollback.yaml."""
import pytest

from app.config import get_settings


@pytest.fixture
def conf(tmp_path, monkeypatch):
    path = tmp_path / "scrollback.yaml"
    monkeypatch.setenv("SCROLLBACK_CONFIG", str(path))
    for k in ("MAX_KEYFRAMES", "RECALL__DAILY_LIMIT", "DIGEST__WEEKDAY"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    yield path
    get_settings.cache_clear()


def test_get_config_shape_and_no_secrets(authed, conf):
    r = authed.get("/api/config")
    assert r.status_code == 200
    d = r.json()
    assert d["exists"] is False and d["path"] == str(conf) and d["version"] == "missing"
    assert d["config"]["pipeline"]["steps"]["visual"]["max_keyframes"] == 10
    assert [s["name"] for s in d["steps"]][:2] == ["fetch", "media"] and d["steps"][0]["required"]
    assert d["schema"]["properties"]["pipeline"] and "instagram" in d["source_kinds"]
    assert d["origins"]["recall.daily_limit"]["source"] in ("default", "env", ".env")
    assert any(t["name"] == "understand" for t in d["prompts"]["templates"])
    text = r.text
    for secret in ("test-token", "test-secret", "database_url", "app_token", "session_secret", "reel:reel"):
        assert secret not in text


def test_put_round_trip_preserves_comments_and_backs_up(authed, conf):
    conf.write_text("# my notes about this file\nrecall:\n  daily_limit: 6  # six is plenty\n")
    get_settings.cache_clear()
    version = authed.get("/api/config").json()["version"]
    r = authed.put("/api/config", json={"version": version, "patch": {
        "recall": {"daily_limit": 8}, "pipeline": {"steps": {"craft": {"enabled": False}}, "per_source": {"web": {"skip": ["visual"]}}},
        "digest": {"weekday": "friday"}}})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["config"]["recall"]["daily_limit"] == 8 and d["config"]["digest"]["weekday"] == "friday"
    assert d["origins"]["recall.daily_limit"]["source"] == "yaml"
    assert d["steps"][4]["name"] == "craft" and d["steps"][4]["enabled"] is False
    text = conf.read_text()
    assert "# my notes about this file" in text and "# six is plenty" in text and "daily_limit: 8" in text
    assert (conf.parent / "scrollback.yaml.bak").read_text().count("daily_limit: 6") == 1
    assert get_settings().pipeline.step("craft").enabled is False  # live without a restart
    # null = back to the default (key removed from the file)
    r = authed.put("/api/config", json={"version": d["version"], "patch": {"digest": {"weekday": None}}})
    assert r.json()["config"]["digest"]["weekday"] == "monday" and "weekday" not in conf.read_text()


def test_new_file_gets_schema_header(authed, conf):
    r = authed.put("/api/config", json={"patch": {"recall": {"daily_limit": 3}}})
    assert r.status_code == 200
    assert conf.read_text().startswith("# yaml-language-server: $schema=")


def test_put_rejects_invalid_values_naming_the_key(authed, conf):
    r = authed.put("/api/config", json={"patch": {"pipeline": {"steps": {"visual": {"max_keyframes": 0}}}}})
    assert r.status_code == 422 and any("pipeline.steps.visual.max_keyframes" in e for e in r.json()["detail"]["errors"])
    r = authed.put("/api/config", json={"patch": {"pipeline": {"steps": {"fetch": {"enabled": False}}}}})
    assert r.status_code == 422 and "can't be turned off" in r.text
    r = authed.put("/api/config", json={"patch": {"app_token": "x"}})
    assert r.status_code == 422
    r = authed.put("/api/config", json={"patch": {"ai": {"provider": "nope-cli"}}})
    assert r.status_code == 422 and "ai.provider" in r.text
    assert not conf.exists()


def test_put_conflict_when_file_changed(authed, conf):
    version = authed.get("/api/config").json()["version"]
    conf.write_text("recall:\n  daily_limit: 4\n")
    r = authed.put("/api/config", json={"version": version, "patch": {"recall": {"daily_limit": 9}}})
    assert r.status_code == 409


def test_env_values_are_read_only(authed, conf, monkeypatch):
    monkeypatch.setenv("MAX_KEYFRAMES", "4")
    get_settings.cache_clear()
    d = authed.get("/api/config").json()
    assert d["origins"]["pipeline.steps.visual.max_keyframes"] == {"source": "env", "var": "MAX_KEYFRAMES"}
    r = authed.put("/api/config", json={"patch": {"pipeline": {"steps": {"visual": {"max_keyframes": 6}}}}})
    assert r.status_code == 422 and "MAX_KEYFRAMES" in r.text


def test_requires_auth(client):
    assert client.get("/api/config").status_code == 401
