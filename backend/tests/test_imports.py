"""Bulk import: preview, dedupe, permissions, queueing at import priority, progress, pause/resume/cancel, quick
import and "understand later". yt-dlp is always faked: nothing here reaches the network."""
import sys
import types
from pathlib import Path

import pytest
from sqlalchemy import func, select, text

from app import importer, jobs
from app.import_parsers import Found
from app.models import Chunk, Import, Reel

FIX = Path(__file__).parent / "fixtures" / "imports"
LINKS = ("https://www.instagram.com/reel/C1a2b3c4d5E/ https://youtu.be/dQw4w9WgXcQ https://example.com/a "
         "https://example.com/b https://www.instagram.com/some.creator/ http://localhost:8000/x")


def _preview(client, text=None, file=None):
    files = {"file": file} if file else None
    data = {"text": text} if text is not None else {}
    return client.post("/api/imports/preview", data=data, files=files)


def _jobs(session, reel_id):
    return session.execute(text("SELECT task_name, priority, status, scheduled_at FROM procrastinate_jobs "
                                "WHERE (args->>'reel_id')::int = :r ORDER BY id"), {"r": reel_id}).all()


def test_auth_required(client):
    assert client.post("/api/imports/preview", data={"text": "https://example.com/a"}).status_code == 401
    assert client.get("/api/imports").status_code == 401


def test_preview_sorts_links_and_estimates(authed, db_session):
    r = _preview(authed, LINKS)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "draft" and p["source"] == "text" and p["links"] == 4 and p["new"] == 4
    assert {k: v["new"] for k, v in p["by_kind"].items()} == {"instagram": 1, "youtube": 1, "web": 2}
    assert p["skipped"]["profiles"] == 1 and p["skipped"]["private"] == 1
    est = p["estimate"]
    assert est["saves"] == 4 and est["full"] > est["without_research"] > 0 and est["quick"] == 0
    assert db_session.scalar(select(func.count()).select_from(Reel)) == 0  # nothing queued by a preview


def test_preview_dedupes_against_your_library_and_the_server(authed, db_session, member):
    authed.post("/api/reels", json={"text": "https://example.com/a?utm_source=newsletter"})  # same key as example.com/a
    other, oc = member("Other")
    oc.post("/api/reels", json={"text": "https://youtu.be/dQw4w9WgXcQ"})  # on the server, not in my library
    p = _preview(authed, LINKS).json()
    assert (p["new"], p["have"], p["server"]) == (2, 1, 1)
    assert p["by_kind"]["web"] == {"new": 1, "have": 1, "server": 0, "examples": ["https://example.com/b"]}


def test_preview_upload_bookmarks(authed):
    with open(FIX / "bookmarks.html", "rb") as f:
        p = _preview(authed, file=("bookmarks.html", f.read(), "text/html")).json()
    assert p["source"] == "bookmarks" and p["filename"] == "bookmarks.html"
    assert p["new"] == 4 and p["skipped"]["private"] == 2 and p["skipped"]["repeats"] == 1  # essay twice (utm dropped)


def test_preview_upload_instagram_export(authed):
    with open(FIX / "saved_posts_label_values.json", "rb") as f:
        p = _preview(authed, file=("saved_posts.json", f.read(), "application/json")).json()
    assert p["source_label"] == "Instagram saved posts"
    assert p["by_kind"] == {"instagram": {"new": 1, "have": 0, "server": 0,
                                          "examples": ["https://www.instagram.com/reel/DEf1Gh2Ij3K/"]}}
    assert p["skipped"]["profiles"] == 1 and p["skipped"]["repeats"] == 1


def test_preview_refuses_big_files_and_empty_input(authed, monkeypatch):
    monkeypatch.setattr(importer, "MAX_UPLOAD", 100)
    r = _preview(authed, file=("big.txt", b"https://example.com/a " * 50, "text/plain"))
    assert r.status_code == 413
    assert _preview(authed, "no links here").status_code == 422
    assert authed.post("/api/imports/preview", data={}).status_code == 422
    r = _preview(authed, file=("x.zip", b"PK\x03\x04garbage", "application/zip"))
    assert r.status_code == 422 and "zip" in r.json()["detail"]


def test_youtube_playlist_is_expanded_with_yt_dlp_flat(authed, monkeypatch, tmp_path):
    calls = []

    class FakeYDL:
        def __init__(self, opts):
            calls.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            assert not download and url == "https://www.youtube.com/playlist?list=PLx1"
            return {"entries": [{"id": "dQw4w9WgXcQ"}, {"id": "9bZkp7q19f0"}, None, {"id": "bad"}]}

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL))
    p = _preview(authed, "https://www.youtube.com/playlist?list=PLx1").json()
    assert p["source"] == "youtube_playlist" and p["by_kind"]["youtube"]["new"] == 2
    assert calls[0]["extract_flat"] is True and "cookiefile" not in calls[0]


def test_watch_later_without_youtube_cookies_explains(authed, monkeypatch):
    class FailingYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            raise RuntimeError("This playlist is private")

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FailingYDL))
    r = _preview(authed, "https://www.youtube.com/playlist?list=WL")
    assert r.status_code == 422 and "Takeout" in r.json()["detail"]


def test_watch_later_uses_a_copy_of_the_cookies(tmp_path, monkeypatch):
    (tmp_path / "instagram_cookies.txt").write_text(".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx\n")
    seen = {}

    class FakeYDL:
        def __init__(self, opts):
            seen.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            return {"entries": [{"id": "dQw4w9WgXcQ"}]}

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL))
    cookies = importer.youtube_cookies(tmp_path)
    assert cookies is not None
    assert importer.expand_playlist("https://www.youtube.com/playlist?list=WL", 10, cookies) == [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"]
    assert seen["cookiefile"] != str(cookies) and seen["playlistend"] == 10


def _start(client, iid, **body):
    return client.post(f"/api/imports/{iid}/start", json=body)


def test_start_queues_new_links_as_imported_saves_at_low_priority(authed, db_session, owner_vault):
    p = _preview(authed, LINKS).json()
    r = _start(authed, p["id"], kinds=["web", "youtube"])
    assert r.status_code == 200, r.text
    prog = r.json()
    assert prog["status"] == "running" and prog["imported"] == 3 and prog["waiting"] == 3 and prog["ready"] == 0
    reels = db_session.scalars(select(Reel).where(Reel.import_id == p["id"])).all()
    assert sorted(r.kind for r in reels) == ["web", "web", "youtube"]
    for reel in reels:
        assert reel.source == "import" and reel.status == "queued" and reel.current_step == "fetch"
        assert [vi.vault_id for vi in reel.vault_items] == [owner_vault]
        assert [(t, prio) for t, prio, *_ in _jobs(db_session, reel.id)] == [("process_reel", jobs.IMPORT_PRIORITY)]
    assert db_session.get(Import, p["id"]).entries == []
    assert _start(authed, p["id"]).status_code == 409  # only once


def test_a_new_share_runs_before_imported_ones(authed, db_session):
    p = _preview(authed, "https://example.com/a https://example.com/b").json()
    _start(authed, p["id"])
    shared = authed.post("/api/reels", json={"text": "https://example.com/fresh"}).json()["id"]
    first = db_session.execute(text("SELECT (args->>'reel_id')::int FROM procrastinate_jobs WHERE status = 'todo' "
                                    "ORDER BY priority DESC, id ASC LIMIT 1")).scalar()
    assert first == shared


def test_existing_items_join_the_chosen_vault_without_reprocessing(authed, db_session, member, owner_vault):
    other, oc = member("Other")
    theirs = oc.post("/api/reels", json={"text": "https://example.com/a"}).json()["id"]
    p = _preview(authed, "https://example.com/a https://example.com/b").json()
    prog = _start(authed, p["id"]).json()
    assert prog["added"] == 1 and prog["imported"] == 1
    reel = db_session.get(Reel, theirs)
    assert owner_vault in {vi.vault_id for vi in reel.vault_items} and reel.import_id is None
    assert len(_jobs(db_session, theirs)) == 1  # only the job from their own share


def test_vault_permissions_match_single_saves(authed, db_session, member):
    from app.models import Vault, VaultMember

    viewer, vc = member("Viewer")
    shared = Vault(name="Crew", kind="shared", created_by=viewer.id)
    db_session.add(shared)
    db_session.flush()
    db_session.add(VaultMember(vault_id=shared.id, user_id=viewer.id, role="viewer"))
    db_session.flush()
    p = _preview(vc, "https://example.com/a").json()
    assert _start(vc, p["id"], vaults=[shared.id]).status_code == 403  # viewers can't add
    p2 = _preview(authed, "https://example.com/a").json()
    assert _start(authed, p2["id"], vaults=[shared.id]).status_code == 422  # not a member: "no vault called"
    assert db_session.scalar(select(func.count()).select_from(Reel)) == 0


def test_imports_are_private_to_their_maker(authed, member):
    p = _preview(authed, "https://example.com/a").json()
    _, oc = member("Other")
    assert oc.get(f"/api/imports/{p['id']}").status_code == 404
    assert _start(oc, p["id"]).status_code == 404
    assert oc.post(f"/api/imports/{p['id']}/cancel").status_code == 404
    assert oc.get("/api/imports").json()["imports"] == []


def test_cap_per_import(authed, db_session, monkeypatch):
    monkeypatch.setattr(importer, "MAX_PER_IMPORT", 2)
    p = _preview(authed, " ".join(f"https://example.com/{i}" for i in range(5))).json()
    assert p["over_cap"] == 3 and p["estimate"]["saves"] == 2
    prog = _start(authed, p["id"]).json()
    assert prog["imported"] == 2 and prog["over_cap"] == 3


def test_disabled_source_kinds_are_skipped(authed, monkeypatch):
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(type(s), "source_enabled", lambda self, kind: kind != "youtube")
    p = _preview(authed, LINKS).json()
    assert "youtube" not in p["by_kind"] and p["skipped"]["turned_off_kinds"] == {"youtube": 1}


def test_pause_resume_cancel(authed, db_session, owner_vault):
    p = _preview(authed, "https://example.com/a https://example.com/b https://example.com/c").json()
    _start(authed, p["id"])
    ids = [r.id for r in db_session.scalars(select(Reel).where(Reel.import_id == p["id"]).order_by(Reel.id))]
    assert authed.post(f"/api/imports/{p['id']}/pause").json()["status"] == "paused"
    far = db_session.execute(text("SELECT bool_and(scheduled_at > now() + interval '50 years') FROM procrastinate_jobs "
                                  "WHERE (args->>'reel_id')::int = ANY(:ids)"), {"ids": ids}).scalar()
    assert far
    assert authed.post(f"/api/imports/{p['id']}/resume").json()["status"] == "running"
    due = db_session.execute(text("SELECT bool_and(scheduled_at <= now()) FROM procrastinate_jobs "
                                  "WHERE (args->>'reel_id')::int = ANY(:ids)"), {"ids": ids}).scalar()
    assert due
    db_session.get(Reel, ids[0]).status = "ready"  # one already done: it stays
    db_session.flush()
    prog = authed.post(f"/api/imports/{p['id']}/cancel").json()
    assert prog["status"] == "cancelled" and prog["imported"] == 1 and prog["cancelled"] == 2
    assert db_session.get(Reel, ids[1]) is None and db_session.get(Reel, ids[0]) is not None
    statuses = db_session.execute(text("SELECT count(*) FROM procrastinate_jobs WHERE status = 'todo' "
                                       "AND (args->>'reel_id')::int = ANY(:ids)"), {"ids": ids[1:]}).scalar()
    assert statuses == 0
    assert authed.post(f"/api/imports/{p['id']}/pause").status_code == 409


def test_cancel_keeps_an_item_someone_else_saved_meanwhile(authed, db_session, member):
    p = _preview(authed, "https://example.com/a").json()
    _start(authed, p["id"])
    rid = db_session.scalar(select(Reel.id).where(Reel.import_id == p["id"]))
    _, oc = member("Other")
    assert oc.post("/api/reels", json={"text": "https://example.com/a"}).json()["id"] == rid
    authed.post(f"/api/imports/{p['id']}/cancel")
    reel = db_session.get(Reel, rid)
    assert reel is not None and reel.import_id is None and reel.status == "queued"
    assert [s for _, _, s, _ in _jobs(db_session, rid)][-1] == "todo"  # queued again, as their own save


def test_list_and_progress(authed, db_session):
    p = _preview(authed, "https://example.com/a https://example.com/b").json()
    _start(authed, p["id"])
    rid = db_session.scalar(select(Reel.id).where(Reel.import_id == p["id"]).limit(1))
    db_session.get(Reel, rid).status = "ready"
    db_session.flush()
    lst = authed.get("/api/imports").json()
    assert lst["cap"] == importer.MAX_PER_IMPORT and [i["id"] for i in lst["imports"]] == [p["id"]]
    prog = authed.get(f"/api/imports/{p['id']}").json()
    assert (prog["imported"], prog["ready"], prog["waiting"]) == (2, 1, 1)


# ---------- quick import ----------

def test_quick_import_fetches_and_indexes_without_ai(authed, db_session, tmp_path):
    from app.config import get_settings
    from tests.fakes import FakeAnalyzer, make_deps

    p = _preview(authed, "https://example.com/rome").json()
    prog = _start(authed, p["id"], mode="quick").json()
    assert prog["mode"] == "quick"
    reel = db_session.scalar(select(Reel).where(Reel.import_id == p["id"]))
    assert reel.features == {"quick": True}
    assert [(t, prio) for t, prio, *_ in _jobs(db_session, reel.id)] == [("quick_import", jobs.IMPORT_PRIORITY)]

    analyzer = FakeAnalyzer()
    deps = make_deps(tmp_path, analyzer=analyzer)
    importer.quick_process(db_session, reel.id, deps)
    db_session.refresh(reel)
    assert reel.status == "ready" and reel.current_step is None and reel.features["quick"] is True
    assert reel.body_text and analyzer.calls == 0 and not reel.insights and reel.summary is None
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.reel_id == reel.id)) > 0
    assert authed.get(f"/api/imports/{p['id']}").json()["quick_ready"] == 1

    # "Understand these": the rest of the pipeline, from the first step quick import skipped
    r = authed.post(f"/api/imports/{p['id']}/understand").json()
    assert r["queued"] == 1
    db_session.refresh(reel)
    assert reel.status == "queued" and reel.current_step == importer.resume_step("web", get_settings()) == "transcribe"
    assert "quick" not in reel.features
    from app.pipeline.steps import process_reel

    process_reel(db_session, reel.id, deps)
    db_session.refresh(reel)
    assert reel.status == "ready" and reel.summary and analyzer.calls == 1


def test_understand_one_item_from_its_page(authed, db_session, tmp_path, member):
    from tests.fakes import make_deps

    p = _preview(authed, "https://example.com/rome").json()
    _start(authed, p["id"], mode="quick")
    reel = db_session.scalar(select(Reel).where(Reel.import_id == p["id"]))
    assert authed.post(f"/api/imports/items/{reel.id}/understand").status_code == 409  # not fetched yet
    importer.quick_process(db_session, reel.id, make_deps(tmp_path))
    _, oc = member("Stranger")
    assert oc.post(f"/api/imports/items/{reel.id}/understand").status_code == 404
    r = authed.post(f"/api/imports/items/{reel.id}/understand")
    assert r.status_code == 200 and r.json()["status"] == "queued"
    assert _jobs(db_session, reel.id)[-1][:2] == ("process_reel", 0)  # someone is looking at it: normal priority


def test_quick_failure_is_recorded_like_the_pipeline(authed, db_session, tmp_path):
    from app.pipeline.fetch import DownloadFailed
    from tests.fakes import make_deps

    class Broken:
        def download(self, url, dest_dir, cookies):
            raise DownloadFailed("That page is gone.")

    p = _preview(authed, "https://example.com/gone").json()
    _start(authed, p["id"], mode="quick")
    reel = db_session.scalar(select(Reel).where(Reel.import_id == p["id"]))
    importer.quick_process(db_session, reel.id, make_deps(tmp_path, fetchers={"web": Broken()}))
    db_session.refresh(reel)
    assert (reel.status, reel.current_step, reel.error) == ("failed", "fetch", "That page is gone.")
    assert authed.get(f"/api/imports/{p['id']}").json()["failed"] == 1


def test_route_item_keeps_retried_quick_items_quick_and_silences_imports(db_session):
    from types import SimpleNamespace

    from app.pipeline.steps import Deps

    quick = Reel(source_key="web:q.example/1", url="https://q.example/1", kind="web", status="failed",
                 features={"quick": True}, import_id=None)
    db_session.add(quick)
    db_session.flush()
    deps = SimpleNamespace(notifier=object())
    assert importer.route_item(db_session, "process_reel", quick.id, deps)[0] == "quick_import"
    imp = Import(user_id=quick.vault_items[0].added_by, status="running")
    db_session.add(imp)
    db_session.flush()
    quick.import_id, quick.processed_at = imp.id, func.now()
    db_session.flush()
    kind, d2 = importer.route_item(db_session, "process_reel", quick.id, deps)
    assert kind == "process_reel" and d2.notifier is None and deps.notifier is not None
    real = Deps(storage=None, fetchers={}, transcriber=None, shots=None, ocr=None, analyzer=None, embedder=None,
                notifier=object())
    assert importer.route_item(db_session, "process_reel", quick.id, real)[1].notifier is None


def test_estimate_halves_without_automatic_research(monkeypatch):
    from app.config import get_settings

    s = get_settings()
    auto = importer.estimate({"instagram": 300, "youtube": 60, "web": 52}, s)
    assert s.research.mode == "auto" and auto["full"] > auto["without_research"]
    assert 8 <= auto["per_save"] <= 12
    monkeypatch.setattr(s.research, "mode", "manual")
    manual = importer.estimate({"instagram": 300, "youtube": 60, "web": 52}, s)
    assert manual["full"] == manual["without_research"] == auto["without_research"]


def test_sort_links_private_hosts():
    from app.config import get_settings

    entries, skipped = importer.sort_links(["http://10.0.0.5/a", "http://nas.local/x", "http://intranet/wiki",
                                            "http://[::1]/", "https://8.8.8.8/dns", "https://example.com/"],
                                           get_settings())
    assert [e["u"] for e in entries] == ["https://8.8.8.8/dns", "https://example.com/"] and skipped["private"] == 4


def test_draft_preview_reads_back(authed):
    p = _preview(authed, "https://example.com/a").json()
    again = authed.get(f"/api/imports/{p['id']}").json()
    assert again["status"] == "draft" and again["new"] == 1


@pytest.mark.parametrize("name", ["pocket.csv", "raindrop.csv", "readwise_reader.csv", "takeout_old.csv", "saved_posts.html"])
def test_every_fixture_previews(authed, name):
    with open(FIX / name, "rb") as f:
        r = _preview(authed, file=(name, f.read(), "application/octet-stream"))
    assert r.status_code == 201 and r.json()["new"] >= 1


def test_found_helper_dedupes_nothing():
    f = Found()
    f.add("https://a.example/x")
    f.add("https://a.example/x")
    assert len(f.links) == 2  # repeats are counted by sort_links, by dedupe key

