"""The Inspect AI quality eval: read-only dataset, stored-notes solver, model-graded rubric scorer. No real AI calls."""
import json
from pathlib import Path

import pytest
from sqlalchemy import text

from app.models import Insight, Reel, Topic

quality = pytest.importorskip("evals.quality")

O200K_URL = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"


def _tokenizer_reachable() -> bool:
    """inspect_ai's eval() counts tokens with tiktoken's o200k_base, downloaded once into tiktoken's cache. True when
    it's cached or the download host answers (CI has network, so these tests still run there)."""
    import hashlib
    import os
    import socket
    import tempfile

    cache = os.environ.get("TIKTOKEN_CACHE_DIR") or os.environ.get("DATA_GYM_CACHE_DIR") or \
        os.path.join(tempfile.gettempdir(), "data-gym-cache")
    if cache and os.path.exists(os.path.join(cache, hashlib.sha1(O200K_URL.encode()).hexdigest())):
        return True
    try:
        socket.create_connection(("openaipublic.blob.core.windows.net", 443), timeout=3).close()
        return True
    except OSError:
        return False


needs_tokenizer = pytest.mark.skipif(not _tokenizer_reachable(),
                                     reason="offline and tiktoken's o200k_base isn't cached (inspect_ai needs it)")

VERDICT = {**{d: {"score": 4, "reason": "fine"} for d in quality.DIMS}, "craft": {"score": 0, "reason": "not a video"},
           "title": {"score": 2, "reason": "generic"}, "failure_modes": ["generic_title", "none"],
           "worst_problem": "The title is generic."}


@pytest.fixture
def library(db_session, tmp_path):
    frames = tmp_path / "reels" / "1" / "frames"
    frames.mkdir(parents=True)
    for k in range(6):
        (frames / f"f{k}.jpg").write_bytes(b"\xff\xd8fake")
    shelf = Topic(name="Psychology")
    for n, kind in enumerate(["instagram", "instagram", "web"]):
        r = Reel(source_key=f"EV{n}", url=f"https://x/{n}", kind=kind, status="ready", title=f"Item {n}",
                 summary="About loss aversion", caption="Losses loom larger than gains", tags=["loss aversion"],
                 frames_dir="reels/1/frames" if n == 0 else None, features={"quality": {"score": 80}})
        r.insights = [Insight(position=0, text="Losses feel ~2x as strong as gains", importance="core",
                              question="How much stronger do losses feel?", answer="About twice")]
        r.topics = [shelf]
        db_session.add(r)
    db_session.add(Reel(source_key="EVX", url="u", status="processing"))  # not ready: never sampled
    db_session.flush()
    return tmp_path


def test_samples_are_stratified_and_carry_sources_notes_and_frames(db_session, library):
    samples = quality.load_samples(db_session.connection(), n=10, seed=1, data_dir=library)
    assert sorted(s.metadata["kind"] for s in samples) == ["instagram", "instagram", "web"]
    first = next(s for s in samples if s.metadata["title"] == "Item 0")
    content = first.input[0].content
    prompt = content[0].text
    assert "<caption>\nLosses loom larger than gains" in prompt and "[0] (core, fact) Losses feel" in prompt
    assert "Topic: Psychology" in prompt and "4 keyframes/images" in prompt
    images = [c.image for c in content[1:]]
    assert len(images) == quality.MAX_IMAGES and images[0].endswith("f0.jpg") and images[-1].endswith("f5.jpg")
    assert first.metadata["quality_score"] == 80


@needs_tokenizer
def test_eval_scores_every_dimension_with_a_mock_grader(db_session, library, tmp_path):
    from inspect_ai import eval
    from inspect_ai.model import ModelOutput, get_model

    seen = []

    def grade(messages, tools, tool_choice, config):
        seen.append((messages[0].role, config.response_schema.name if config.response_schema else None))
        return ModelOutput.from_content("mockllm/model", json.dumps(VERDICT))

    samples = quality.load_samples(db_session.connection(), n=10, seed=1, data_dir=library)
    log = eval(quality.quality_task(samples), model_roles={"grader": get_model("mockllm/model", custom_outputs=grade)},
               log_dir=str(tmp_path / "logs"), display="none")[0]
    assert log.status == "success" and seen == [("system", "judgement")] * 3
    metrics = {s.name: s.metrics for s in log.results.scores}
    assert metrics["title"]["mean"].value == 2 and metrics["summary"]["mean"].value == 4
    assert metrics["overall"]["mean"].value == pytest.approx(3.75)
    assert "craft" in metrics  # n/a everywhere: reported, but no zeros dragging the mean down
    score = next(iter(log.samples[0].scores.values()))
    assert score.value["craft"] is None and score.metadata["failure_modes"] == ["generic_title"]
    md = quality.summarize_log(log)
    assert "generic_title: 3" in md and "| title | 2 | 3 |" in md and "| instagram | 2 | 3.75 |" in md


@needs_tokenizer
def test_unparseable_verdict_is_unscored_not_a_crash(db_session, library, tmp_path):
    from inspect_ai import eval
    from inspect_ai.model import ModelOutput, get_model

    samples = quality.load_samples(db_session.connection(), n=1, seed=1, data_dir=library)
    bad = get_model("mockllm/model", custom_outputs=lambda *a: ModelOutput.from_content("m", '{"title": 3}'))
    log = eval(quality.quality_task(samples), model_roles={"grader": bad}, log_dir=str(tmp_path / "logs"),
               display="none")[0]
    score = next(iter(log.samples[0].scores.values()))
    assert log.status == "success" and "unparseable" in score.explanation


def test_scrollback_model_api_routes_through_the_active_provider(monkeypatch, tmp_path):
    import asyncio

    import app.ai as ai
    from inspect_ai.model import ChatMessageSystem, ChatMessageUser, ContentImage, ContentText, GenerateConfig
    from inspect_ai.model import ResponseSchema, get_model
    from inspect_ai.util import JSONSchema

    calls = []

    class P:
        def structured(self, prompt, schema, *, task, system, images=(), timeout=None, model=None):
            calls.append(("structured", prompt, task, system, [Path(i).read_bytes() for i in images], model))
            return {"answer": "ok"}

        def stream(self, prompt, *, task, system, timeout=None, model=None):
            calls.append(("stream", prompt, task, system, [], model))
            yield from ("a", "b")
    monkeypatch.setattr(ai, "get_provider", lambda: P())

    import base64

    img = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8jpeg").decode()  # what Inspect hands a model API
    m = get_model("scrollback/fast", memoize=False)
    schema = ResponseSchema(name="r", json_schema=JSONSchema.model_validate(
        {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}))
    msgs = [ChatMessageSystem(content="SYS"),
            ChatMessageUser(content=[ContentText(text="judge this"), ContentImage(image=img)])]
    out = asyncio.run(m.generate(msgs, config=GenerateConfig(response_schema=schema)))
    assert json.loads(out.completion) == {"answer": "ok"}
    kind, prompt, task, system, images, model = calls[0]
    assert (kind, prompt, task, system, model) == ("structured", "judge this", "fast", "SYS", None)
    assert images == [b"\xff\xd8jpeg"]  # the inlined data: URI reaches the provider as a file
    out = asyncio.run(get_model("scrollback/ask:some-model", memoize=False).generate("hi"))
    assert out.completion == "ab" and calls[1][2] == "ask" and calls[1][5] == "some-model"


def test_dataset_connection_is_read_only():
    from app.config import get_settings

    eng = quality.read_only_engine(get_settings().database_url)
    try:
        with eng.connect() as conn:
            assert conn.execute(text("SHOW default_transaction_read_only")).scalar() == "on"
            with pytest.raises(Exception, match="read-only"):
                conn.execute(text("UPDATE reels SET title = title WHERE false"))
    finally:
        eng.dispose()
