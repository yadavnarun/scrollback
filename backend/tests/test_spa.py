import pytest


@pytest.fixture
def spa_client(db_session, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.db import get_session
    from app.main import create_app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>APP</html>")
    (dist / "sw.js").write_text("self.x=1")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def test_spa_routes_return_index(spa_client):
    for path in ["/", "/share?text=x", "/reels/5", "/ask/3"]:
        r = spa_client.get(path)
        assert r.status_code == 200 and "APP" in r.text


def test_static_files_served(spa_client):
    assert spa_client.get("/assets/app.js").text == "console.log(1)"
    r = spa_client.get("/sw.js")
    assert r.text == "self.x=1" and "no-cache" in r.headers["cache-control"]


def test_api_404_is_json(spa_client):
    r = spa_client.get("/api/nope")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")


def test_share_target_fallback_redirects(spa_client):
    r = spa_client.post("/share-target", data={"text": "see https://youtu.be/abcDEF12345", "title": "T"},
                        follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/share?") and "youtu.be" in r.headers["location"]
