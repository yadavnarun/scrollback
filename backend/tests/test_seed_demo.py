"""scripts/seed_demo.py (README "Try it with demo data") still fits the schema and shows up for the owner."""
import importlib.util
from pathlib import Path

import pytest

from app.vaults import instance_owner_id
from tests.fakes import FakeEmbedder

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_demo.py"


def _load():
    spec = importlib.util.spec_from_file_location("seed_demo", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_seed_demo_fills_the_owners_library(authed, db_session, tmp_path):
    seed_demo = _load()
    owner = seed_demo.seed(db_session, FakeEmbedder(), tmp_path)
    assert owner == instance_owner_id(db_session)

    today = authed.get("/api/today").json()
    assert len(today["just_understood"]) == 6 and today["just_understood"][0]["core_insight"]
    assert today["recall"]["due"] > 0 and today["connection"] and today["digest"]
    assert authed.get("/api/review/today").json()
    rid = today["just_understood"][0]["id"]
    assert authed.get(f"/api/reels/{rid}").json()["insights"]
    convs = authed.get("/api/conversations").json()
    assert len(convs) == 2
    msgs = authed.get(f"/api/conversations/{convs[0]['id']}").json()["messages"]
    assert msgs[-1]["citations"]
    assert authed.get("/api/digests").json()[0]["citations"]
    topics = {t["name"]: t for t in authed.get("/api/topics").json()}
    assert authed.get(f"/api/topics/{topics['Video Editing']['id']}").json()["synthesis_citations"]
    assert {c["name"] for c in authed.get("/api/collections").json()} >= {"Content ideas", "Projects"}
    assert "Interests" in authed.get("/api/profile").json()["markdown"]

    with pytest.raises(seed_demo.NotEmpty):  # never mixes into a library that has items
        seed_demo.seed(db_session, FakeEmbedder(), tmp_path)
