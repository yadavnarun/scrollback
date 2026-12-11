from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import Insight, PushSubscription, Reel, ReviewCard, Topic
from app.notify import recall_reminder_due
from app.pipeline.fetch import DownloadFailed
from app.pipeline.steps import process_reel
from tests.fakes import FakeDownloader, make_deps


class FakeNotifier:
    def __init__(self): self.sent = []

    def send(self, session, title, body, url, user_ids=None):
        self.sent.append((title, body, url))


import base64  # noqa: E402

P256DH = base64.urlsafe_b64encode(b"\x04" + bytes(range(64))).rstrip(b"=").decode()
AUTH = base64.urlsafe_b64encode(bytes(16)).rstrip(b"=").decode()


def test_subscribe_and_unsubscribe(authed, db_session):
    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": P256DH, "auth": AUTH}}
    assert authed.post("/api/push/subscribe", json=sub).status_code == 200
    assert authed.post("/api/push/subscribe", json=sub).status_code == 200  # idempotent
    assert len(db_session.scalars(select(PushSubscription)).all()) == 1
    key = authed.get("/api/push/key").json()["public_key"]
    assert isinstance(key, str) and len(key) > 40
    assert authed.post("/api/push/unsubscribe", json={"endpoint": sub["endpoint"]}).status_code == 200
    assert db_session.scalars(select(PushSubscription)).all() == []


def test_notifies_when_item_is_filed(db_session, tmp_path):
    db_session.add(Topic(name="psychology")); db_session.flush()
    r = Reel(source_key="N1", url="https://www.instagram.com/reel/N1/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path); deps.notifier = FakeNotifier()
    process_reel(db_session, r.id, deps)
    title, body, url = deps.notifier.sent[0]
    assert "psychology" in title and body == r.title and url == f"/reels/{r.id}"


def test_notifies_on_failure_but_not_while_auto_retrying(db_session, tmp_path):
    from app.pipeline.fetch import TemporaryFailure

    r = Reel(kind="web", source_key="N2", url="https://x/y", status="queued", current_step="fetch"); db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path, fetchers={"web": FakeDownloader(error=TemporaryFailure("429"))}); deps.notifier = FakeNotifier()
    process_reel(db_session, r.id, deps)
    assert deps.notifier.sent == []
    deps2 = make_deps(tmp_path, fetchers={"web": FakeDownloader(error=DownloadFailed("The page returned HTTP 404."))}); deps2.notifier = FakeNotifier()
    process_reel(db_session, r.id, deps2)
    assert deps2.notifier.sent and deps2.notifier.sent[0][0].startswith("Couldn't")


def test_recall_reminder_due_once_a_day_after_9(db_session):
    r = Reel(source_key="RR", url="u", status="ready"); db_session.add(r); db_session.flush()
    i = Insight(reel_id=r.id, position=0, text="t", question="q?", answer="a"); db_session.add(i); db_session.flush()
    db_session.add(ReviewCard(insight_id=i.id, due_at=datetime.now(timezone.utc) - timedelta(hours=1))); db_session.flush()
    nine = datetime.now().astimezone().replace(hour=9, minute=30)
    assert recall_reminder_due(db_session, now=nine, last_sent=None) is True
    assert recall_reminder_due(db_session, now=nine, last_sent=nine.date()) is False
    assert recall_reminder_due(db_session, now=nine.replace(hour=7), last_sent=None) is False


def test_reminder_not_marked_sent_when_nothing_delivered(db_session, tmp_path, monkeypatch):
    import json

    from app.config import get_settings
    from app.models import PushSubscription
    from app.notify import maybe_send_recall_reminder
    import app.notify as notify

    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    db_session.add(PushSubscription(endpoint="https://e/1", p256dh="k", auth="a")); db_session.flush()
    monkeypatch.setattr(notify, "recall_reminder_due", lambda s, now=None, last_sent=None, user_id=None: True)

    class Failing:
        def send(self, session, title, body, url, user_ids=None): return 0
    maybe_send_recall_reminder(db_session, Failing())
    assert not (tmp_path / "state.json").exists()

    class Works:
        def send(self, session, title, body, url, user_ids=None): return 1
    maybe_send_recall_reminder(db_session, Works())
    assert json.loads((tmp_path / "state.json").read_text())["recall_reminder"]


def test_subscribe_rejects_garbage_keys(authed):
    """Audit: endpoint https://push.invalid.example/abc with keys "BAD" was accepted."""
    for keys in ({"p256dh": "BAD", "auth": AUTH}, {"p256dh": P256DH, "auth": "BAD"}):
        r = authed.post("/api/push/subscribe", json={"endpoint": "https://push.example/abc", "keys": keys})
        assert r.status_code == 422


def test_push_test_says_why_it_failed(authed, db_session, monkeypatch):
    r = authed.post("/api/push/test").json()
    assert r["ok"] is False and r["devices"] == 0 and "No device" in r["error"]
    db_session.add(PushSubscription(endpoint="https://push.example/x", p256dh=P256DH, auth=AUTH)); db_session.flush()
    import pywebpush

    def refuse(*a, **k):
        class R: status_code = 400
        raise pywebpush.WebPushException("bad", response=R())
    monkeypatch.setattr(pywebpush, "webpush", refuse)
    r = authed.post("/api/push/test").json()
    assert r["ok"] is False and r["devices"] == 1 and "HTTP 400" in r["error"]


def test_recall_reminder_leads_with_a_real_question(db_session):
    from app.notify import recall_teaser
    from app.vaults import instance_owner_id

    uid = instance_owner_id(db_session)
    assert recall_teaser(db_session, uid)[0] == "Today's recall is ready"  # nothing due: the generic nudge
    r = Reel(source_key="RT", url="u", status="ready"); db_session.add(r); db_session.flush()
    for n, q in enumerate(["Why does compound interest beat timing the market?", "second?"]):
        i = Insight(reel_id=r.id, position=n, text="t", question=q, answer="a"); db_session.add(i); db_session.flush()
        db_session.add(ReviewCard(insight_id=i.id, user_id=uid, due_at=datetime.now(timezone.utc) - timedelta(hours=2 - n)))
    db_session.flush()
    title, body = recall_teaser(db_session, uid)
    assert title == "Do you remember?"
    assert body == "Why does compound interest beat timing the market? (+1 more, about a minute)"
