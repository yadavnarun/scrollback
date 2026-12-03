from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.db import get_session
from app.models import PushSubscription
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
        return v


@router.post("/subscribe")
def subscribe(body: Sub, session: Session = Depends(get_session)):
    s = session.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if s is None:
        s = PushSubscription(endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth)
        session.add(s)
    else:
        s.p256dh, s.auth = body.keys.p256dh, body.keys.auth
    session.commit()
    return {"ok": True}


class Endpoint(BaseModel):
    endpoint: str


@router.post("/unsubscribe")
def unsubscribe(body: Endpoint, session: Session = Depends(get_session)):
    s = session.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if s:
        session.delete(s)
        session.commit()
    return {"ok": True}


@router.post("/test")
def test(session: Session = Depends(get_session)):
    """Send a test notification. On failure, `error` says why in plain words (and `devices` how many are set up)."""
    notifier = WebPushNotifier()
    devices = len(session.scalars(select(PushSubscription)).all())
    delivered = notifier.send(session, "Scrollback", "Notifications are on.", "/")
    error = None
    if not delivered:
        error = ("No device is set up for notifications yet — turn them on in Settings on your phone."
                 if not devices else notifier.last_error or "The push service didn't accept the notification.")
    return {"ok": delivered > 0, "delivered": delivered, "devices": devices, "error": error}
