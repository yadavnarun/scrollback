from sqlalchemy import select

from app import jobs
from app.models import Insight, Job, Reel, Topic, TopicSynthesis
from app.synthesis import maybe_enqueue_synthesis, synthesize_topic


class FakeSynth:
    def __init__(self): self.calls = []

    def synthesize(self, topic: str, sources):
        self.calls.append((topic, sources))
        return "- Losses loom larger than gains [1][2]"


def _topic_with_items(db, n):
    t = Topic(name="Behavioral Economics"); db.add(t); db.flush()
    for i in range(n):
        r = Reel(source_key=f"ts{i}", url="u", status="ready", title=f"Item {i}", summary=f"summary {i}")
        r.insights = [Insight(position=0, text=f"insight {i}", importance="core")]
        r.topics = [t]; db.add(r)
    db.flush()
    return t


def test_synthesize_topic_stores_markdown_and_citations(db_session, owner_vault):
    t = _topic_with_items(db_session, 3)
    fs = FakeSynth()
    synthesize_topic(db_session, t.id, fs)  # no vault: the owner's personal vault
    ts = db_session.get(TopicSynthesis, (t.id, owner_vault))
    assert ts.markdown.startswith("- Losses") and ts.item_count == 3 and ts.built_at
    topic_name, sources = fs.calls[0]
    assert topic_name == "Behavioral Economics" and len(sources) == 3
    assert sorted(s.text for s in sources)[0].count("insight 0") == 1  # every item is a source (order = newest first)
    assert [c["n"] for c in ts.citations] == [1, 2, 3]


def test_enqueue_when_enough_new_items(db_session, owner_vault):
    t = _topic_with_items(db_session, 1)
    assert maybe_enqueue_synthesis(db_session, t) is False  # too few items
    _topic_with_items_more = [Reel(source_key=f"m{i}", url="u", status="ready", topics=[t]) for i in range(2)]
    db_session.add_all(_topic_with_items_more); db_session.flush()
    assert maybe_enqueue_synthesis(db_session, t) is True
    assert maybe_enqueue_synthesis(db_session, t) is True  # dedupes to the same pending job
    assert len(db_session.scalars(select(Job).where(Job.kind == f"synthesize_topic:{t.id}@{owner_vault}")).all()) == 1


def test_topic_api_returns_synthesis_and_refresh_enqueues(authed, db_session, owner_vault):
    t = _topic_with_items(db_session, 2)
    db_session.add(TopicSynthesis(topic_id=t.id, vault_id=owner_vault, markdown="- x [1]",
                                  citations=[{"n": 1, "reel_id": 1, "title": "T"}], item_count=2))
    db_session.flush()
    body = authed.get(f"/api/topics/{t.id}").json()
    assert body["synthesis"] == "- x [1]" and body["new_since_synthesis"] == 0 and body["count"] == 2
    assert authed.post(f"/api/topics/{t.id}/synthesize").status_code == 202
    assert db_session.scalar(select(Job).where(Job.kind == f"synthesize_topic:{t.id}@{owner_vault}")) is not None


def test_worker_handles_synthesis_job(db_session, tmp_path, owner_vault):
    from app.pipeline.steps import handle_job
    from tests.fakes import make_deps

    t = _topic_with_items(db_session, 3)
    job = jobs.enqueue(db_session, None, kind=f"synthesize_topic:{t.id}@{owner_vault}")
    deps = make_deps(tmp_path)
    deps.synthesizer = FakeSynth()
    handle_job(db_session, job, deps)
    assert db_session.get(TopicSynthesis, (t.id, owner_vault)).markdown
    legacy = jobs.enqueue(db_session, None, kind=f"synthesize_topic:{t.id}")  # queued before vaults: personal
    handle_job(db_session, legacy, deps)
    assert len(deps.synthesizer.calls) == 2
