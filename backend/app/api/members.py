"""Members: who am I, my devices and tokens, invite links, "sign in another device", and the owner's user admin.

GET    /api/me                       user, vaults (with my role), personal vault id, how I'm signed in
PATCH  /api/me                       {name}
GET    /api/me/sessions              my signed-in devices        DELETE /api/me/sessions/{id}   sign one out
GET    /api/me/tokens                my access tokens            POST /api/me/tokens {name} -> token (shown once)
DELETE /api/me/tokens/{id}
POST   /api/me/device-link           one-time link to sign this account in on another device
GET    /api/invites                  invites I can manage        POST /api/invites  {vault_id?, role?, name?, expires_hours?}
DELETE /api/invites/{id}             revoke
GET    /api/invites/preview?token=   (no auth) what a link is for, so the join page can explain it
POST   /api/invites/redeem           (no auth) {token, name?, device_name?} -> signs the device in
GET    /api/users                    everyone on this server (id, name) — to add people to a vault
GET    /api/admin/users              owner: users with devices/tokens/vaults counts
PATCH  /api/admin/users/{id}         owner: {name?, disabled?}   (disabling signs them out everywhere)
DELETE /api/admin/users/{id}/sessions  owner: sign a user out everywhere (sessions and tokens)
"""
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth import (PAT_PREFIX, client_key, current_user, device_label, limiter, new_token, require_owner,
                      start_session, token_hash, authenticate)
from app.config import get_settings
from app.db import get_session
from app.models import ApiToken, DeviceSession, Invite, User, Vault, VaultItem, VaultMember
from app.vaults import at_least, create_user, memberships, personal_vault_id

router = APIRouter(prefix="/api")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def user_out(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "created_at": _iso(u.created_at),
            "disabled": u.disabled_at is not None}


def vaults_of(session: Session, user_id: int) -> list[dict]:
    """The user's vaults with their role, item and member counts (personal first)."""
    roles = memberships(session, user_id)
    if not roles:
        return []
    items = dict(session.execute(select(VaultItem.vault_id, func.count()).where(VaultItem.vault_id.in_(roles))
                                 .group_by(VaultItem.vault_id)).all())
    members = dict(session.execute(select(VaultMember.vault_id, func.count()).where(VaultMember.vault_id.in_(roles))
                                   .group_by(VaultMember.vault_id)).all())
    rows = session.scalars(select(Vault).where(Vault.id.in_(roles))).all()
    rows = sorted(rows, key=lambda v: (v.kind != "personal", v.name.lower(), v.id))
    return [vault_out(v, roles[v.id], items.get(v.id, 0), members.get(v.id, 0)) for v in rows]


def vault_out(v: Vault, role: str | None, items: int | None = None, members: int | None = None) -> dict:
    return {"id": v.id, "name": v.name, "kind": v.kind, "context": v.context, "role": role,
            "created_by": v.created_by, "created_at": _iso(v.created_at), "item_count": items, "member_count": members}


@router.get("/me")
def me(request: Request, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return {"ok": True, "user": user_out(user), "vaults": vaults_of(session, user.id),
            "personal_vault_id": personal_vault_id(session, user.id),
            "auth": getattr(request.state, "auth", None), "session_id": getattr(request.state, "session_id", None)}


class MeIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.patch("/me")
def edit_me(body: MeIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    user.name = body.name.strip()[:80] or user.name
    session.commit()
    return user_out(user)


# ---------- devices ----------

def _session_out(ds: DeviceSession, current: int | None) -> dict:
    return {"id": ds.id, "label": ds.label, "created_at": _iso(ds.created_at), "last_used_at": _iso(ds.last_used_at),
            "current": ds.id == current}


@router.get("/me/sessions")
def my_sessions(request: Request, user: User = Depends(current_user), session: Session = Depends(get_session)):
    rows = session.scalars(select(DeviceSession).where(DeviceSession.user_id == user.id,
                                                       DeviceSession.revoked_at.is_(None))
                           .order_by(DeviceSession.last_used_at.desc().nulls_last(), DeviceSession.id.desc())).all()
    current = getattr(request.state, "session_id", None)
    return [_session_out(ds, current) for ds in rows]


@router.delete("/me/sessions/{sid}", status_code=204)
def revoke_session(sid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    ds = session.get(DeviceSession, sid)
    if ds is None or ds.user_id != user.id:
        raise HTTPException(status_code=404, detail="Device not found")
    ds.revoked_at = ds.revoked_at or _now()
    session.commit()
    return Response(status_code=204)


# ---------- personal access tokens ----------

def _token_out(t: ApiToken) -> dict:
    return {"id": t.id, "name": t.name, "prefix": t.prefix, "created_at": _iso(t.created_at),
            "last_used_at": _iso(t.last_used_at)}


@router.get("/me/tokens")
def my_tokens(user: User = Depends(current_user), session: Session = Depends(get_session)):
    rows = session.scalars(select(ApiToken).where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
                           .order_by(ApiToken.id.desc())).all()
    return [_token_out(t) for t in rows]


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.post("/me/tokens", status_code=201)
def create_token(body: TokenIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """A token for the browser extension / iOS Shortcut (Authorization: Bearer <token>). Shown only here, once."""
    token = new_token(PAT_PREFIX)
    t = ApiToken(user_id=user.id, name=body.name.strip(), token_hash=token_hash(token), prefix=token[:10])
    session.add(t)
    session.commit()
    return _token_out(t) | {"token": token}


@router.delete("/me/tokens/{tid}", status_code=204)
def revoke_token(tid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    t = session.get(ApiToken, tid)
    if t is None or t.user_id != user.id:
        raise HTTPException(status_code=404, detail="Token not found")
    t.revoked_at = t.revoked_at or _now()
    session.commit()
    return Response(status_code=204)


# ---------- invite and device links ----------

def _invite_out(session: Session, inv: Invite, token: str | None = None) -> dict:
    vault = session.get(Vault, inv.vault_id) if inv.vault_id else None
    status = ("revoked" if inv.revoked_at else "used" if inv.used_at else
              "expired" if inv.expires_at < _now() else "active")
    out = {"id": inv.id, "kind": inv.kind, "vault_id": inv.vault_id, "vault_name": vault.name if vault else None,
           "role": inv.role, "name": inv.name, "created_by": inv.created_by, "created_at": _iso(inv.created_at),
           "expires_at": _iso(inv.expires_at), "used_at": _iso(inv.used_at), "used_by": inv.used_by, "status": status}
    if token:
        out |= {"token": token, "path": f"/join/{token}"}
    return out


class InviteIn(BaseModel):
    vault_id: int | None = None
    role: Literal["owner", "editor", "viewer"] = "editor"
    name: str | None = Field(default=None, max_length=80)
    expires_hours: int | None = Field(default=None, ge=1, le=24 * 30)


@router.post("/invites", status_code=201)
def create_invite(body: InviteIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """An invite link (single use, expiring). The instance owner can invite anyone, to the server or to any vault
    they own; a vault owner can invite people to their shared vault. The link is returned once (`token`/`path`)."""
    if body.vault_id is None:
        if user.role != "owner":
            raise HTTPException(status_code=403, detail="Only the owner of this Scrollback can invite people to it")
    else:
        vault = session.get(Vault, body.vault_id)
        role = memberships(session, user.id).get(body.vault_id)
        if vault is None or role is None:
            raise HTTPException(status_code=404, detail="Vault not found")
        if not at_least(role, "owner"):
            raise HTTPException(status_code=403, detail="Only a vault owner can invite people to it")
        if vault.kind == "personal":
            raise HTTPException(status_code=422, detail="A personal vault can't be shared — make a shared vault")
    hours = body.expires_hours or get_settings().members.invite_expiry_hours
    token = new_token()
    inv = Invite(token_hash=token_hash(token), kind="member", created_by=user.id, vault_id=body.vault_id,
                 role=body.role if body.vault_id else None, name=(body.name or "").strip() or None,
                 expires_at=_now() + timedelta(hours=hours))
    session.add(inv)
    session.commit()
    return _invite_out(session, inv, token)


@router.get("/invites")
def list_invites(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Member invites I made (the instance owner sees every member invite)."""
    q = select(Invite).where(Invite.kind == "member")
    if user.role != "owner":
        q = q.where(Invite.created_by == user.id)
    return [_invite_out(session, i) for i in session.scalars(q.order_by(Invite.id.desc()).limit(200))]


@router.delete("/invites/{iid}", status_code=204)
def revoke_invite(iid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    inv = session.get(Invite, iid)
    if inv is None or (user.role != "owner" and inv.created_by != user.id):
        raise HTTPException(status_code=404, detail="Invite not found")
    inv.revoked_at = inv.revoked_at or _now()
    session.commit()
    return Response(status_code=204)


@router.post("/me/device-link", status_code=201)
def device_link(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """A one-time link (show it as a QR code) that signs this account in on another device."""
    minutes = get_settings().members.device_link_minutes
    token = new_token()
    inv = Invite(token_hash=token_hash(token), kind="device", created_by=user.id, user_id=user.id,
                 expires_at=_now() + timedelta(minutes=minutes))
    session.add(inv)
    session.commit()
    return _invite_out(session, inv, token)


def _inviter_still_allowed(session: Session, inv: Invite) -> bool:
    """A vault invite works only while its maker is still an active owner of that vault: a link made by someone
    since removed or demoted (whom the other owners can't see in their invite list) must not let anyone in."""
    if inv.kind != "member" or inv.vault_id is None:
        return True
    maker = session.get(User, inv.created_by) if inv.created_by else None
    if maker is None or maker.disabled_at is not None:
        return False
    return at_least(memberships(session, maker.id).get(inv.vault_id), "owner")


def _usable(session: Session, token: str) -> Invite | None:
    inv = session.scalar(select(Invite).where(Invite.token_hash == token_hash(token)).with_for_update())
    if inv is None or inv.used_at or inv.revoked_at or inv.expires_at < _now():
        return None
    if not _inviter_still_allowed(session, inv):
        return None
    return inv


@router.get("/invites/preview")
def preview_invite(token: str, request: Request, session: Session = Depends(get_session)):
    key = client_key(request, "invite")
    limiter.check(key)
    inv = _usable(session, token)
    session.rollback()  # release the row lock
    if inv is None:
        limiter.fail(key)
        raise HTTPException(status_code=404, detail="This link has expired or was already used. Ask for a new one.")
    inviter = session.get(User, inv.created_by) if inv.created_by else None
    vault = session.get(Vault, inv.vault_id) if inv.vault_id else None
    return {"kind": inv.kind, "inviter": inviter.name if inviter else None, "vault_name": vault.name if vault else None,
            "role": inv.role, "name": inv.name, "expires_at": _iso(inv.expires_at)}


class RedeemIn(BaseModel):
    token: str
    name: str | None = Field(default=None, max_length=80)
    device_name: str | None = Field(default=None, max_length=200)


@router.post("/invites/redeem")
def redeem(body: RedeemIn, request: Request, response: Response, session: Session = Depends(get_session)):
    """Use an invite / device link. Member invite: creates the member (with their personal vault), adds them to the
    invited vault, and signs this device in. Opened by someone already signed in, a vault invite just adds them to
    the vault. Device link: signs its user in on this device. Each link works once."""
    key = client_key(request, "invite")
    limiter.check(key)
    already = authenticate(request, Response(), session, get_settings())  # before the row lock (it may commit)
    inv = _usable(session, body.token)
    if inv is None:
        session.rollback()
        limiter.fail(key)
        raise HTTPException(status_code=404, detail="This link has expired or was already used. Ask for a new one.")
    label = device_label(request, body.device_name)
    if inv.kind == "device":
        user = session.get(User, inv.user_id) if inv.user_id else None
        if user is None or user.disabled_at is not None:
            raise HTTPException(status_code=404, detail="This link has expired or was already used. Ask for a new one.")
        joined_existing = False
    elif already is not None and inv.vault_id is not None:
        user, joined_existing = already, True
    else:
        name = (body.name or inv.name or "").strip()
        if not name:
            raise HTTPException(status_code=422, detail="Tell us your name")
        user, joined_existing = create_user(session, name), False
    if inv.vault_id is not None and inv.kind == "member":
        m = session.get(VaultMember, (inv.vault_id, user.id))
        if m is None:
            session.add(VaultMember(vault_id=inv.vault_id, user_id=user.id, role=inv.role or "viewer"))
    inv.used_at, inv.used_by = _now(), user.id
    if not joined_existing:
        start_session(session, response, user, label)
    session.commit()
    return {"ok": True, "user": user_out(user), "vault_id": inv.vault_id, "joined_existing": joined_existing}


# ---------- users ----------

@router.get("/users")
def list_users(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Everyone on this server (names only) — for adding people to a vault."""
    rows = session.scalars(select(User).where(User.disabled_at.is_(None)).order_by(User.id)).all()
    return [{"id": u.id, "name": u.name, "role": u.role} for u in rows]


@router.get("/admin/users")
def admin_users(owner: User = Depends(require_owner), session: Session = Depends(get_session)):
    def counts(model, col):
        return dict(session.execute(select(col, func.count()).where(model.revoked_at.is_(None)).group_by(col)).all())
    sessions_n = counts(DeviceSession, DeviceSession.user_id)
    tokens_n = counts(ApiToken, ApiToken.user_id)
    vaults_n = dict(session.execute(select(VaultMember.user_id, func.count()).group_by(VaultMember.user_id)).all())
    return [user_out(u) | {"sessions": sessions_n.get(u.id, 0), "tokens": tokens_n.get(u.id, 0),
                           "vaults": vaults_n.get(u.id, 0)}
            for u in session.scalars(select(User).order_by(User.id))]


class AdminUserIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    disabled: bool | None = None


def _sign_out_everywhere(session: Session, user_id: int) -> None:
    now = _now()
    session.execute(update(DeviceSession).where(DeviceSession.user_id == user_id, DeviceSession.revoked_at.is_(None))
                    .values(revoked_at=now))
    session.execute(update(ApiToken).where(ApiToken.user_id == user_id, ApiToken.revoked_at.is_(None))
                    .values(revoked_at=now))


@router.patch("/admin/users/{uid}")
def admin_edit_user(uid: int, body: AdminUserIn, owner: User = Depends(require_owner),
                    session: Session = Depends(get_session)):
    u = session.get(User, uid)
    if u is None:
        raise HTTPException(status_code=404, detail="User not found")
    if body.name is not None:
        u.name = body.name.strip()
    if body.disabled is not None:
        if u.role == "owner":
            raise HTTPException(status_code=422, detail="The owner can't be disabled")
        u.disabled_at = (u.disabled_at or _now()) if body.disabled else None
        if body.disabled:
            _sign_out_everywhere(session, u.id)
    session.commit()
    return user_out(u)


@router.delete("/admin/users/{uid}/sessions", status_code=204)
def admin_sign_out(uid: int, owner: User = Depends(require_owner), session: Session = Depends(get_session)):
    if session.get(User, uid) is None:
        raise HTTPException(status_code=404, detail="User not found")
    _sign_out_everywhere(session, uid)
    session.commit()
    return Response(status_code=204)
