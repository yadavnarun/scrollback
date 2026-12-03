import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel

from app.config import Settings, get_settings

COOKIE = "rm_session"
router = APIRouter(prefix="/api")


def _serializer(settings: Settings) -> URLSafeSerializer:
    return URLSafeSerializer(settings.session_secret, salt="session")


def _token_ok(settings: Settings, token: str | None) -> bool:
    return bool(token) and hmac.compare_digest(token, settings.app_token)


def require_auth(request: Request, settings: Settings = Depends(get_settings)) -> None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer ") and _token_ok(settings, header[7:].strip()):
        return
    cookie = request.cookies.get(COOKIE)
    if cookie:
        try:
            if _serializer(settings).loads(cookie) == "owner":
                return
        except BadSignature:
            pass
    raise HTTPException(status_code=401, detail="Not signed in")


class LoginIn(BaseModel):
    token: str


@router.post("/login")
def login(body: LoginIn, response: Response, settings: Settings = Depends(get_settings)):
    if not _token_ok(settings, body.token):
        raise HTTPException(status_code=401, detail="Wrong access code")
    response.set_cookie(
        COOKIE, _serializer(settings).dumps("owner"), httponly=True, samesite="lax",
        secure=settings.cookie_secure, max_age=60 * 60 * 24 * 365,
    )
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me", dependencies=[Depends(require_auth)])
def me():
    return {"ok": True}


@router.get("/health")
def health():
    return {"ok": True}
