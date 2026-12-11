"""Opt-in Web Push: item filed / failed, and one Recall reminder a day."""
import base64
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import PushSubscription

log = logging.getLogger("reel.notify")
REMINDER_HOUR = 9  # default; recall.reminder_hour in the config wins


class Notifier(Protocol):
    def send(self, session: Session, title: str, body: str, url: str,
             user_ids: list[int] | None = None) -> int | None: ...


def _vapid_path() -> Path:
    return Path(get_settings().data_dir).resolve() / "vapid_private.pem"


def vapid_public_key() -> str:
    """Application server key (base64url, uncompressed P-256 point); generates the key pair on first use."""
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid01

    path = _vapid_path()
    if not path.exists():
        v = Vapid01()
        v.generate_keys()
        path.parent.mkdir(parents=True, exist_ok=True)
        v.save_key(str(path))
        path.chmod(0o600)
    v = Vapid01.from_file(str(path))
    raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class WebPushNotifier:
    last_error: str | None = None

    def send(self, session: Session, title: str, body: str, url: str, user_ids: list[int] | None = None) -> int:
        """Returns how many devices accepted the notification. `user_ids`: only those users' devices."""
        from pywebpush import WebPushException, webpush

        self.last_error: str | None = None  # the first failure, in plain words (for /api/push/test)
        q = select(PushSubscription)
        if user_ids is not None:
            q = q.where(PushSubscription.user_id.in_(list(user_ids) or [-1]))
        subs = session.scalars(q).all()
        if not subs:
            return 0
        delivered = 0
        vapid_public_key()  # make sure keys exist
        payload = json.dumps({"title": title, "body": body, "url": url})
        for s in subs:
            try:
                webpush({"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}}, payload,
                        vapid_private_key=str(_vapid_path()), vapid_claims={"sub": "mailto:scrollback@localhost"},
                        timeout=10)
                delivered += 1
            except WebPushException as e:
                status = getattr(e.response, "status_code", None)
                if status in (404, 410):  # subscription gone (app uninstalled / permission revoked)
                    session.delete(s)
                    self.last_error = self.last_error or ("A device's notification subscription has expired — turn "
                                                          "notifications off and on again on that device.")
                else:
                    log.warning("push failed: %s", e)
                    self.last_error = self.last_error or (f"The push service refused the notification (HTTP {status})."
                                                          if status else "Couldn't reach the push service.")
            except Exception as e:  # noqa: BLE001 — a notification must never break processing
                log.exception("push failed")
                self.last_error = self.last_error or f"Couldn't send the notification ({type(e).__name__})."
        session.commit()
        return delivered


def safe_notify(notifier: Notifier | None, session: Session, title: str, body: str, url: str,
                user_ids: list[int] | None = None) -> int:
    """Send to every device (user_ids None) or to these users' devices. Never raises."""
    if notifier is None:
        return 0
    try:
        return notifier.send(session, title, body, url, user_ids=user_ids) or 0
    except Exception:  # noqa: BLE001
        log.exception("notify failed")
        return 0


def recall_reminder_due(session: Session, now: datetime | None = None, last_sent: date | None = None,
                        user_id: int | None = None) -> bool:
    from app.review import due_today

    now = now or datetime.now().astimezone()
    if now.hour < get_settings().recall.reminder_hour or last_sent == now.date():
        return False
    if user_id is None:
        from app.vaults import instance_owner_id

        user_id = instance_owner_id(session)
    return bool(due_today(session, user_id, 1))


def recall_teaser(session: Session, user_id: int) -> tuple[str, str]:
    """The reminder leads with today's first question: a real question earns the tap a generic nudge doesn't."""
    from app.review import daily_limit, due_today

    cards = due_today(session, user_id, daily_limit())
    q = next((c.insight.question for c in cards if c.insight.question), None)
    if not q:
        return "Today's recall is ready", "A minute of recall keeps what you saved."
    more = len(cards) - 1
    tail = f" (+{more} more, about a minute)" if more > 0 else ""
    return "Do you remember?", (q if len(q) <= 140 else q[:139].rstrip() + "…") + tail


def _state_path() -> Path:
    return Path(get_settings().data_dir).resolve() / "state.json"


def maybe_send_recall_reminder(session: Session, notifier: Notifier | None) -> None:
    """One reminder a day per user with a device set up and cards due."""
    if notifier is None:
        return
    users = list(dict.fromkeys(session.scalars(select(PushSubscription.user_id).order_by(PushSubscription.user_id))))
    if not users:
        return
    try:
        state = json.loads(_state_path().read_text())
    except (OSError, ValueError):
        state = {}
    from app.vaults import instance_owner_id

    owner = instance_owner_id(session)
    changed = False
    for uid in users:
        key = "recall_reminder" if uid == owner else f"recall_reminder:{uid}"  # the owner keeps the old key
        last = date.fromisoformat(state[key]) if state.get(key) else None
        if not recall_reminder_due(session, last_sent=last, user_id=uid):
            continue
        title, body = recall_teaser(session, uid)
        if not safe_notify(notifier, session, title, body, "/recall", user_ids=[uid]):
            continue  # nothing delivered — try again at the next check
        state[key] = datetime.now().astimezone().date().isoformat()
        changed = True
    if changed:
        _state_path().write_text(json.dumps(state))
