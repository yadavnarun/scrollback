"""Who is asking: sessions, personal access tokens, invite links and the legacy APP_TOKEN.

- Browser: a signed cookie holding a device-session token (`sessions` row; revocable, listed as "devices").
  A cookie from before members existed (signed "owner") still works and is upgraded to a session on first use.
- Bearer: a personal access token (`api_tokens`, for the extension / iOS Shortcut), or APP_TOKEN (= the instance
  owner, as before).
- POST /api/login with APP_TOKEN signs the instance owner in on this device.
- Invite and "sign in another device" links are redeemed in app.api.members (single use, expiring, rate limited).

Every token is random (32 bytes) and stored as its SHA-256 only. `current_user` is the dependency every router uses.
"""
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_session
from app.models import ApiToken, DeviceSession, User

COOKIE = "rm_session"
COOKIE_MAX_AGE = 60 * 60 * 24 * 365
TOUCH_EVERY = timedelta(minutes=5)  # last_used_at is refreshed at most this often (no write per request)
PAT_PREFIX = "sbp_"
router = APIRouter(prefix="/api")


def _serializer(settings: Settings) -> URLSafeSerializer:
    return URLSafeSerializer(settings.session_secret, salt="session")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(32)


def _app_token_ok(settings: Settings, token: str | None) -> bool:
    return bool(token) and hmac.compare_digest(token, settings.app_token)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------- rate limiting (failed attempts per client address, in memory) ----------

class FailureLimiter:
    """Allows `max_failures` failed attempts per key in a sliding `window_s`; then refuses until old ones age out.
    Only failures count, so normal sign-ins never lock anyone out. Per process (one API process per install)."""

    def __init__(self, window_s: int = 600):
        self.window_s = window_s
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, key: str, now: float) -> deque:
        q = self._hits[key]
        while q and q[0] <= now - self.window_s:
            q.popleft()
        return q

    def check(self, key: str) -> None:
        limit = get_settings().members.max_failed_logins
        with self._lock:
            q = self._trim(key, time.monotonic())
            if len(q) >= limit:
                wait = int(q[0] + self.window_s - time.monotonic()) + 1
                raise HTTPException(status_code=429, detail=f"Too many failed attempts. Try again in {wait // 60 + 1} min.",
                                    headers={"Retry-After": str(max(wait, 1))})

    def fail(self, key: str) -> None:
        with self._lock:
            self._trim(key, time.monotonic()).append(time.monotonic())

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = FailureLimiter()


def client_key(request: Request, what: str) -> str:
    host = request.client.host if request.client else "?"
    return f"{what}:{host}"


# ---------- sessions ----------

def start_session(session: Session, response: Response, user: User, label: str | None,
                  settings: Settings | None = None) -> DeviceSession:
    """A new device session for `user`, set as this response's cookie."""
    settings = settings or get_settings()
    token = new_token()
    ds = DeviceSession(user_id=user.id, token_hash=token_hash(token), label=(label or "")[:200] or None,
                       last_used_at=_now())
    session.add(ds)
    session.flush()
    response.set_cookie(COOKIE, _serializer(settings).dumps({"s": token}), httponly=True, samesite="lax",
                        secure=settings.cookie_secure, max_age=COOKIE_MAX_AGE)
    return ds


def device_label(request: Request, given: str | None = None) -> str:
    if given and given.strip():
        return given.strip()[:200]
    ua = request.headers.get("user-agent", "")
    for name in ("iPhone", "iPad", "Android", "Macintosh", "Windows", "Linux"):
        if name in ua:
            browser = next((b for b in ("Edg", "Firefox", "Chrome", "Safari") if b in ua), "browser")
            return f"{'Edge' if browser == 'Edg' else browser} on {'Mac' if name == 'Macintosh' else name}"
    return ua[:80] or "Unknown device"


def _touch(row, session: Session) -> None:
    now = _now()
    last = row.last_used_at
    if last is None or now - (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) > TOUCH_EVERY:
        row.last_used_at = now
        session.commit()  # nothing else is pending yet: this runs before the endpoint


def _active(user: User | None) -> User | None:
    return user if user is not None and user.disabled_at is None else None


def _owner(session: Session) -> User | None:
    from app.vaults import instance_owner_id

    oid = instance_owner_id(session)
    return session.get(User, oid) if oid else None


def authenticate(request: Request, response: Response, session: Session, settings: Settings) -> User | None:
    """The signed-in user, or None. Records how (request.state.auth = 'app_token' | 'token' | 'session')."""
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
        if _app_token_ok(settings, token):
            request.state.auth, request.state.session_id = "app_token", None
            return _active(_owner(session))
        pat = session.scalar(select(ApiToken).where(ApiToken.token_hash == token_hash(token),
                                                    ApiToken.revoked_at.is_(None)))
        if pat is not None:
            _touch(pat, session)
            request.state.auth, request.state.session_id = "token", None
            return _active(session.get(User, pat.user_id))
    cookie = request.cookies.get(COOKIE)
    if not cookie:
        return None
    try:
        value = _serializer(settings).loads(cookie)
    except BadSignature:
        return None
    if value == "owner":  # a cookie from before members: the owner; upgrade it to a revocable session
        owner = _active(_owner(session))
        if owner is not None:
            ds = start_session(session, response, owner, device_label(request), settings)
            session.commit()
            request.state.auth, request.state.session_id = "session", ds.id
        return owner
    if isinstance(value, dict) and isinstance(value.get("s"), str):
        ds = session.scalar(select(DeviceSession).where(DeviceSession.token_hash == token_hash(value["s"]),
                                                        DeviceSession.revoked_at.is_(None)))
        if ds is not None:
            _touch(ds, session)
            request.state.auth, request.state.session_id = "session", ds.id
            return _active(session.get(User, ds.user_id))
    return None


def current_user(request: Request, response: Response, session: Session = Depends(get_session),
                 settings: Settings = Depends(get_settings)) -> User:
    user = authenticate(request, response, session, settings)
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


require_auth = current_user  # routers: dependencies=[Depends(require_auth)]


def require_owner(user: User = Depends(current_user)) -> User:
    """The instance owner only (users, invites to the server, AI/pipeline settings, backups)."""
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Only the owner of this Scrollback can do that")
    return user


# ---------- login / logout ----------

class LoginIn(BaseModel):
    token: str
    device_name: str | None = Field(default=None, max_length=200)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, session: Session = Depends(get_session),
          settings: Settings = Depends(get_settings)):
    """The instance owner signs in with APP_TOKEN (a new device session)."""
    key = client_key(request, "login")
    limiter.check(key)
    if not _app_token_ok(settings, body.token):
        limiter.fail(key)
        raise HTTPException(status_code=401, detail="Wrong access code")
    owner = _active(_owner(session))
    if owner is None:
        raise HTTPException(status_code=409, detail="This server has no owner account (run the database migrations)")
    start_session(session, response, owner, device_label(request, body.device_name), settings)
    session.commit()
    return {"ok": True, "user": {"id": owner.id, "name": owner.name, "role": owner.role}}


@router.post("/logout")
def logout(request: Request, response: Response, session: Session = Depends(get_session),
           settings: Settings = Depends(get_settings)):
    """Ends this device's session (server-side too) and clears the cookie."""
    cookie = request.cookies.get(COOKIE)
    if cookie:
        try:
            value = _serializer(settings).loads(cookie)
        except BadSignature:
            value = None
        if isinstance(value, dict) and isinstance(value.get("s"), str):
            ds = session.scalar(select(DeviceSession).where(DeviceSession.token_hash == token_hash(value["s"])))
            if ds is not None and ds.revoked_at is None:
                ds.revoked_at = _now()
                session.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/health")
def health():
    return {"ok": True}
