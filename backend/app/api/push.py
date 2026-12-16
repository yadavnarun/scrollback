from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth
from app.db import get_session
from app.models import PushSubscription, User
from app.notify import WebPushNotifier, vapid_public_key

router = APIRouter(prefix="/api/push", dependencies=[Depends(require_auth)])


@router.get("/key")
def key():
    return {"public_key": vapid_public_key()}


def _b64url_len(v: str) -> int:
    import base64
    import binascii

    try:
        return len(base64.urlsafe_b64decode(v.strip() + "=" * (-len(v.strip()) % 4)))
    except (binascii.Error, ValueError):
        return -1


class Keys(BaseModel):
    """A browser's push keys (RFC 8291): p256dh = uncompressed P-256 point (65 bytes), auth = 16-byte secret."""
    p256dh: str
    auth: str

    @field_validator("p256dh")
    @classmethod
    def p256dh_ok(cls, v: str) -> str:
        if _b64url_len(v) != 65:
            raise ValueError("p256dh must be a base64url-encoded 65-byte P-256 public key")
        return v

    @field_validator("auth")
    @classmethod
    def auth_ok(cls, v: str) -> str:
        if _b64url_len(v) != 16:
            raise ValueError("auth must be a base64url-encoded 16-byte secret")
        return v


class Sub(BaseModel):
    endpoint: str
    keys: Keys

    @field_validator("endpoint")
    @classmethod
    def https_only(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("push endpoints must be https")
        from urllib.parse import urlsplit

        from app.net import is_public_host, private_urls_allowed

        # The server POSTs to this address (and reports the HTTP status back): never to its own network.
        host = urlsplit(v).hostname or ""
        if not host or (not private_urls_allowed() and not is_public_host(host)):
            raise ValueError("push endpoints must be a public push service")
        return v


@router.post("/subscribe")
def subscribe(body: Sub, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """This device gets the signed-in user's notifications (a device moves to whoever subscribed it last)."""
    s = session.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if s is None:
        s = PushSubscription(endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth, user_id=user.id)
        session.add(s)
    else:
        s.p256dh, s.auth, s.user_id = body.keys.p256dh, body.keys.auth, user.id
    session.commit()
    return {"ok": True}


class Endpoint(BaseModel):
    endpoint: str


@router.post("/unsubscribe")
def unsubscribe(body: Endpoint, user: User = Depends(current_user), session: Session = Depends(get_session)):
    s = session.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if s and s.user_id == user.id:
        session.delete(s)
        session.commit()
    return {"ok": True}


@router.post("/test")
def test(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Send a test notification to the user's devices. On failure, `error` says why in plain words (and `devices`
    how many are set up)."""
    notifier = WebPushNotifier()
    devices = len(session.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id)).all())
    delivered = notifier.send(session, "Scrollback", "Notifications are on.", "/", user_ids=[user.id])
    error = None
    if not delivered:
        error = ("No device is set up for notifications yet — turn them on in Settings on your phone."
                 if not devices else notifier.last_error or "The push service didn't accept the notification.")
    return {"ok": delivered > 0, "delivered": delivered, "devices": devices, "error": error}
