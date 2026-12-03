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


def test_app_builds_with_warmup_enabled(monkeypatch):
    import app.main as main
    started = []
    monkeypatch.setenv("REEL_WARMUP", "1")
    monkeypatch.setattr(main, "warm_up_models", lambda: started.append(1))
    main.create_app()
    assert started == [1]
