"""Vaults: shared libraries with members and a context.

GET    /api/vaults                              my vaults (role, counts)
POST   /api/vaults                              {name, context?} -> a shared vault (I'm its owner)
GET    /api/vaults/{id}                         vault + members
PATCH  /api/vaults/{id}                         {name?, context?}            editor+
DELETE /api/vaults/{id}                         owner; not the personal one. Items in no other vault are deleted.
POST   /api/vaults/{id}/members                 {user_id, role}              owner (add someone already on the server)
PATCH  /api/vaults/{id}/members/{user_id}       {role}                       owner
DELETE /api/vaults/{id}/members/{user_id}       owner, or yourself (leave). A vault always keeps one owner.
PATCH  /api/vaults/{id}/items/{reel_id}         {note}  the vault-wide "why we saved this"   editor+
PUT    /api/reels/{id}/vaults                   {vault_ids} exactly these (of the vaults I can edit) hold the item
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.members import vault_out, vaults_of
from app.auth import current_user
from app.db import get_session
from app.models import Reel, User, Vault, VaultItem, VaultMember
from app.vaults import (add_to_vaults, at_least, discard_files, get_visible_reel, memberships, remove_from_vaults,
                        require_role, resolve_scope, vault_refs)

router = APIRouter(prefix="/api")


def _members(session: Session, vault_id: int) -> list[dict]:
    rows = session.scalars(select(VaultMember).where(VaultMember.vault_id == vault_id)
                           .order_by(VaultMember.created_at, VaultMember.user_id)).all()
    return [{"user_id": m.user_id, "name": m.user.name, "role": m.role, "joined_at": m.created_at.isoformat()}
            for m in rows]


def _detail(session: Session, v: Vault, user_id: int) -> dict:
    items = session.scalar(select(func.count()).select_from(VaultItem).where(VaultItem.vault_id == v.id)) or 0
    members = _members(session, v.id)
    return vault_out(v, memberships(session, user_id).get(v.id), items, len(members)) | {"members": members}


@router.get("/vaults")
def list_vaults(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return vaults_of(session, user.id)


class VaultIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    context: str | None = Field(default=None, max_length=4000)


@router.post("/vaults", status_code=201)
def create_vault(body: VaultIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(status_code=422, detail="Give the vault a name")
    v = Vault(name=name, kind="shared", context=(body.context or "").strip() or None, created_by=user.id)
    session.add(v)
    session.flush()
    session.add(VaultMember(vault_id=v.id, user_id=user.id, role="owner"))
    session.commit()
    return _detail(session, v, user.id)


@router.get("/vaults/{vid}")
def get_vault(vid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return _detail(session, require_role(session, user.id, vid, "viewer"), user.id)


class VaultPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    context: str | None = Field(default=None, max_length=4000)


@router.patch("/vaults/{vid}")
def edit_vault(vid: int, body: VaultPatch, user: User = Depends(current_user), session: Session = Depends(get_session)):
    v = require_role(session, user.id, vid, "editor")
    if body.name is not None:
        v.name = " ".join(body.name.split()) or v.name
    if body.context is not None:
        v.context = body.context.strip() or None
    session.commit()
    return _detail(session, v, user.id)


@router.delete("/vaults/{vid}", status_code=204)
def delete_vault(vid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Deletes the vault. Its items stay wherever else they are; an item in no other vault is deleted."""
    v = require_role(session, user.id, vid, "owner")
    if v.kind == "personal":
        raise HTTPException(status_code=422, detail="Your personal vault can't be deleted")
    deleted: list[int] = []
    for reel in session.scalars(select(Reel).join(VaultItem).where(VaultItem.vault_id == vid)).all():
        if remove_from_vaults(session, reel, [vid]):
            deleted.append(reel.id)
    session.delete(v)
    session.commit()
    for rid in deleted:
        discard_files(rid)
    return Response(status_code=204)


# ---------- members ----------

class MemberIn(BaseModel):
    user_id: int
    role: Literal["owner", "editor", "viewer"] = "editor"


def _shared(session: Session, user: User, vid: int, needed: str = "owner") -> Vault:
    v = require_role(session, user.id, vid, needed)
    if v.kind == "personal":
        raise HTTPException(status_code=422, detail="A personal vault can't be shared — make a shared vault")
    return v


@router.post("/vaults/{vid}/members", status_code=201)
def add_member(vid: int, body: MemberIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    v = _shared(session, user, vid)
    other = session.get(User, body.user_id)
    if other is None or other.disabled_at is not None:
        raise HTTPException(status_code=404, detail="User not found")
    m = session.get(VaultMember, (vid, other.id))
    if m is None:
        session.add(VaultMember(vault_id=vid, user_id=other.id, role=body.role))
    else:  # already a member: this changes their role, with the same last-owner rule as PATCH
        if m.role == "owner" and body.role != "owner" and _owners(session, vid) <= 1:
            raise HTTPException(status_code=422, detail="A vault needs at least one owner — make someone else owner first")
        m.role = body.role
    session.commit()
    return _detail(session, v, user.id)


class RoleIn(BaseModel):
    role: Literal["owner", "editor", "viewer"]


def _owners(session: Session, vid: int) -> int:
    return session.scalar(select(func.count()).select_from(VaultMember)
                          .where(VaultMember.vault_id == vid, VaultMember.role == "owner")) or 0


@router.patch("/vaults/{vid}/members/{uid}")
def set_role(vid: int, uid: int, body: RoleIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    v = _shared(session, user, vid)
    m = session.get(VaultMember, (vid, uid))
    if m is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if m.role == "owner" and body.role != "owner" and _owners(session, vid) <= 1:
        raise HTTPException(status_code=422, detail="A vault needs at least one owner — make someone else owner first")
    m.role = body.role
    session.commit()
    return _detail(session, v, user.id)


@router.delete("/vaults/{vid}/members/{uid}", status_code=204)
def remove_member(vid: int, uid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Remove a member (vault owner), or leave (yourself). Items they added stay in the vault."""
    if uid == user.id:
        v = require_role(session, user.id, vid, "viewer")
        if v.kind == "personal":
            raise HTTPException(status_code=422, detail="You can't leave your personal vault")
    else:
        _shared(session, user, vid)
    m = session.get(VaultMember, (vid, uid))
    if m is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if m.role == "owner" and _owners(session, vid) <= 1:
        raise HTTPException(status_code=422, detail="A vault needs at least one owner — make someone else owner first")
    session.delete(m)
    session.commit()
    return Response(status_code=204)


# ---------- items ----------

class ItemNoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=4000)


@router.patch("/vaults/{vid}/items/{reel_id}")
def edit_item_note(vid: int, reel_id: int, body: ItemNoteIn, user: User = Depends(current_user),
                   session: Session = Depends(get_session)):
    """The vault-wide note on an item ("why we saved this"), seen by every member of the vault."""
    require_role(session, user.id, vid, "editor")
    vi = session.get(VaultItem, (vid, reel_id))
    if vi is None:
        raise HTTPException(status_code=404, detail="Item not found in this vault")
    note = (body.note or "").strip() or None
    if note != vi.note:
        vi.note = note
        reel = session.get(Reel, reel_id)
        if reel is not None and reel.status == "ready":
            from app.pipeline.steps import retry_reel

            retry_reel(session, reel_id, from_step="index")  # re-index so the note is searchable in the vault
    session.commit()
    return {"vault_id": vid, "reel_id": reel_id, "note": vi.note}


class ReelVaultsIn(BaseModel):
    vault_ids: list[int]


@router.put("/reels/{reel_id}/vaults")
def set_reel_vaults(reel_id: int, body: ReelVaultsIn, user: User = Depends(current_user),
                    session: Session = Depends(get_session)):
    """Exactly these of my editable vaults hold the item: added to the new ones at once (no reprocessing), removed
    from the others I can edit. Vaults I only view (or don't belong to) are left as they are. An item that ends up
    in no vault is deleted."""
    reel = get_visible_reel(session, resolve_scope(session, user), reel_id)
    roles = memberships(session, user.id)
    wanted = set(body.vault_ids)
    for vid in wanted:
        if vid not in roles:
            raise HTTPException(status_code=404, detail="Vault not found")
        if not at_least(roles[vid], "editor"):
            raise HTTPException(status_code=403, detail="You can only view that vault")
    current = {vi.vault_id for vi in reel.vault_items}
    editable = {v for v, r in roles.items() if at_least(r, "editor")}
    new = add_to_vaults(session, reel, sorted(wanted - current), user.id)
    if new:
        from app.review import seed_cards_for

        seed_cards_for(session, reel, user.id)
        from app.synthesis import after_items_added

        after_items_added(session, reel, new)
    drop = sorted((current & editable) - wanted)
    deleted = remove_from_vaults(session, reel, drop) if drop else False
    session.commit()
    if deleted:
        discard_files(reel_id)
        return {"deleted": True, "vaults": []}
    session.refresh(reel)
    return {"deleted": False, "vaults": vault_refs(session, reel, user.id)}
