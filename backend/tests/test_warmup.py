def test_warmup_loads_models_in_background(monkeypatch):
    import app.main as main
    loaded = []

    class E:
        def embed(self, texts, kind="passage"): loaded.append("embed")
    class R:
        def score(self, q, texts): loaded.append("rerank"); return [0.0]
    monkeypatch.setattr(main, "get_embedder", lambda: E())
    monkeypatch.setattr(main, "get_reranker", lambda: R())
    t = main.warm_up_models()
    t.join(timeout=5)
    assert loaded == ["embed", "rerank"]


def test_app_start_records_the_search_models_then_warms_up(monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main
    from app import search_models
    started = []
    monkeypatch.setenv("REEL_WARMUP", "1")
    monkeypatch.setattr(main, "warm_up_models", lambda: started.append("warm up"))
    monkeypatch.setattr(search_models, "sync_at_startup", lambda: started.append("sync"))
    app = main.create_app()
    assert started == []  # nothing at import time: on start-up
    with TestClient(app):
        assert started == ["sync", "warm up"]  # the recorded models first, so the warm-up loads the right ones
