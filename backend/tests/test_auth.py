def test_requires_auth(client):
    assert client.post("/api/reels", json={"text": "x"}).status_code == 401


def test_wrong_token(client):
    assert client.post("/api/login", json={"token": "nope"}).status_code == 401


def test_bearer_token_works(client):
    r = client.get("/api/me", headers={"Authorization": "Bearer test-token"})
    assert r.status_code == 200


def test_login_cookie_and_logout(client):
    client.post("/api/login", json={"token": "test-token"})
    assert client.get("/api/me").status_code == 200
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401


def test_health_is_public(client):
    assert client.get("/api/health").json() == {"ok": True}
