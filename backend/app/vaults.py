"""Vaults and visibility — the one place that decides who can see and change which saves.

Rule (docs/design/vaults.md): a user can see a reel iff it is in at least one vault they are a member of. Every read
path filters with `visible()` / `visible_sql()` for a `Scope`; every write checks a vault role with `require_role()` or
`writable_reel()`.

Scopes ("shared contexts"): `all` (every vault the user is in), `personal` (their personal vault), `vault:<id>` (one
vault they are a member of). Parse one with `resolve_scope(session, user, "vault:3")`.
"""
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import Reel, User, Vault, VaultItem, VaultMember

ROLES = ("viewer", "editor", "owner")
RANK = {r: n for n, r in enumerate(ROLES)}


def at_least(role: str | None, needed: str) -> bool:
    return role is not None and RANK.get(role, -1) >= RANK[needed]


@dataclass(frozen=True)
class Scope:
    """What one request may see: the user, and the vaults in scope (a subset of the vaults they are a member of)."""
    user_id: int
    vault_ids: tuple[int, ...]
    kind: str = "all"                      # all | personal | vault
    vault_id: int | None = None            # for personal / vault
    roles: dict = field(default_factory=dict, compare=False, hash=False)  # vault_id -> role (all of the user's vaults)

    @property
    def name(self) -> str:
        return "all" if self.kind == "all" else ("personal" if self.kind == "personal" else f"vault:{self.vault_id}")

    @property
    def all_vault_ids(self) -> tuple[int, ...]:
        """Every vault the user belongs to (vault-wide notes and private chunks follow membership, not scope)."""
        return tuple(self.roles) or self.vault_ids


# ---------- reading the user's vaults ----------

def memberships(session: Session, user_id: int) -> dict[int, str]:
    """{vault_id: role} for every vault the user is a member of."""
    return dict(session.execute(select(VaultMember.vault_id, VaultMember.role).where(VaultMember.user_id == user_id)).all())


def personal_vault(session: Session, user_id: int) -> Vault:
    v = session.scalar(select(Vault).where(Vault.kind == "personal", Vault.created_by == user_id))
    if v is None:  # every user gets one; made lazily for users created outside create_user (tests, old data)
        v = Vault(name="Personal", kind="personal", created_by=user_id)
        session.add(v)
        session.flush()
        session.add(VaultMember(vault_id=v.id, user_id=user_id, role="owner"))
        session.flush()
    return v


def personal_vault_id(session: Session, user_id: int) -> int:
    return personal_vault(session, user_id).id


def resolve_scope(session: Session, user: User | int, scope: str | None = "all") -> Scope:
    """Parse `all` / `personal` / `vault:<id>` for this user. A vault they aren't a member of is a 404 (no hint that it
    exists)."""
    uid = user if isinstance(user, int) else user.id
    roles = memberships(session, uid)
    s = (scope or "all").strip().lower()
    if s in ("", "all"):
        return Scope(uid, tuple(sorted(roles)), "all", None, roles)
    if s == "personal":
        pid = personal_vault_id(session, uid)
        roles.setdefault(pid, "owner")
        return Scope(uid, (pid,), "personal", pid, roles)
    if s.startswith("vault:"):
        try:
            vid = int(s.split(":", 1)[1])
        except ValueError:
            raise HTTPException(status_code=422, detail="scope must be all, personal or vault:<id>")
        if vid not in roles:
            raise HTTPException(status_code=404, detail="Vault not found")
        return Scope(uid, (vid,), "vault", vid, roles)
    raise HTTPException(status_code=422, detail="scope must be all, personal or vault:<id>")


# ---------- visibility ----------

def visible(scope: Scope, reel_id_col=Reel.id):
    """SQL condition: the reel (`reel_id_col`) is in one of the scope's vaults."""
    return exists().where(VaultItem.reel_id == reel_id_col, VaultItem.vault_id.in_(scope.vault_ids or (-1,)))


def visible_sql(alias: str = "r") -> str:
    """The same condition for text() SQL; bind `:vault_ids` (a list) with `visible_params(scope)`."""
    return (f"EXISTS (SELECT 1 FROM vault_items vi_ WHERE vi_.reel_id = {alias}.id "
            f"AND vi_.vault_id = ANY(:vault_ids))")


def visible_params(scope: Scope) -> dict:
    return {"vault_ids": list(scope.vault_ids) or [-1]}


def visible_reels(scope: Scope):
    """select(Reel) limited to the scope."""
    return select(Reel).where(visible(scope))


def visible_ids(session: Session, scope: Scope, ids) -> set[int]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return set()
    return set(session.scalars(select(Reel.id).where(Reel.id.in_(ids), visible(scope))))


def get_visible_reel(session: Session, scope: Scope, reel_id: int, what: str = "Reel") -> Reel:
    """The reel, or 404 when it doesn't exist or the user can't see it (indistinguishable, so ids can't be probed)."""
    reel = session.scalar(select(Reel).where(Reel.id == reel_id, visible(scope)))
    if reel is None:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return reel


def reel_vault_roles(session: Session, user_id: int, reel_id: int) -> dict[int, str]:
    """{vault_id: the user's role} for the user's vaults that hold this reel."""
    return dict(session.execute(
        select(VaultMember.vault_id, VaultMember.role)
        .join(VaultItem, VaultItem.vault_id == VaultMember.vault_id)
        .where(VaultMember.user_id == user_id, VaultItem.reel_id == reel_id)).all())


def best_role(roles) -> str | None:
    roles = list(roles)
    return max(roles, key=lambda r: RANK.get(r, -1)) if roles else None


def writable_reel(session: Session, user_id: int, reel_id: int, what: str = "Reel") -> Reel:
    """The reel, if the user can change its shared content (editor or owner of a vault holding it). 404 if they
    can't see it at all, 403 if they only view it."""
    roles = reel_vault_roles(session, user_id, reel_id)
    reel = session.get(Reel, reel_id) if roles else None
    if reel is None:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    if not at_least(best_role(roles.values()), "editor"):
        raise HTTPException(status_code=403, detail="You can only view this item (ask a vault owner to make you an editor)")
    return reel


def require_role(session: Session, user_id: int, vault_id: int, needed: str = "viewer") -> Vault:
    """The vault, if the user has at least `needed` in it (404 when not a member, 403 when the role is too low)."""
    role = session.scalar(select(VaultMember.role).where(VaultMember.vault_id == vault_id, VaultMember.user_id == user_id))
    vault = session.get(Vault, vault_id) if role else None
    if vault is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    if not at_least(role, needed):
        raise HTTPException(status_code=403, detail=f"You need to be a vault {needed} to do that")
    return vault


def resolve_vault_refs(session: Session, user_id: int, refs: list | None, needed: str = "editor") -> list[int]:
    """Vault ids for a share's `vaults: [ids|names]` (default: the personal vault). Names match the user's vaults
    case-insensitively ('personal' = their personal vault). Unknown → 422; too low a role → 403."""
    if not refs:
        return [personal_vault_id(session, user_id)]
    roles = memberships(session, user_id)
    mine = {v.id: v for v in session.scalars(select(Vault).where(Vault.id.in_(list(roles) or [-1])))}
    out: list[int] = []
    for ref in refs:
        vid = None
        if isinstance(ref, int) or (isinstance(ref, str) and ref.strip().isdigit()):
            vid = int(ref) if int(ref) in mine else None
        elif isinstance(ref, str):
            name = ref.strip().lower()
            if name == "personal":
                vid = personal_vault_id(session, user_id)
                roles.setdefault(vid, "owner")
            else:
                vid = next((v.id for v in mine.values() if v.name.strip().lower() == name), None)
        if vid is None:
            raise HTTPException(status_code=422, detail=f"No vault called {ref!r}")
        if not at_least(roles.get(vid), needed):
            raise HTTPException(status_code=403, detail=f"You can't add to the vault {mine[vid].name!r} (viewer)")
        if vid not in out:
            out.append(vid)
    return out


# ---------- adding / removing items ----------

def add_to_vaults(session: Session, reel: Reel, vault_ids: list[int], user_id: int) -> list[int]:
    """Put the reel in these vaults (no-op where it already is). Returns the vaults it was newly added to.
    No reprocessing: a reel is processed once whichever vaults hold it."""
    have = {vi.vault_id for vi in reel.vault_items}
    new = [v for v in vault_ids if v not in have]
    for v in new:
        reel.vault_items.append(VaultItem(vault_id=v, added_by=user_id))
    session.flush()
    return new


def remove_from_vaults(session: Session, reel: Reel, vault_ids: list[int]) -> bool:
    """Take the reel out of these vaults; rewrite (or clear) what those vaults' syntheses/digests cited.
    Deletes the reel (and its files) when no vault holds it any more. Returns True if it was deleted."""
    from app.citations import after_reel_removed, citing

    gone = [vi for vi in reel.vault_items if vi.vault_id in set(vault_ids)]
    if not gone:
        return False
    if len(gone) == len(reel.vault_items):
        delete_reel(session, reel)
        return True
    topics, weeks = citing(session, reel.id, vault_ids=[vi.vault_id for vi in gone])
    for vi in gone:
        reel.vault_items.remove(vi)
    session.flush()
    after_reel_removed(session, topics, weeks)
    return False


def delete_reel(session: Session, reel: Reel) -> None:
    """Delete the item everywhere (caller commits; files are removed after the commit by `discard_files`)."""
    from app.citations import after_reel_removed, citing

    topics, weeks = citing(session, reel.id)
    session.delete(reel)
    session.flush()
    after_reel_removed(session, topics, weeks)


def discard_files(reel_id: int) -> None:
    import shutil

    from app.config import get_settings
    from app.storage import Storage

    shutil.rmtree(Storage(get_settings().data_dir).root / "reels" / str(reel_id), ignore_errors=True)


def vault_refs(session: Session, reel: Reel, user_id: int) -> list[dict]:
    """The vaults holding this reel that the user can see (for the item page), with the vault-wide note."""
    roles = memberships(session, user_id)
    out = []
    for vi in sorted(reel.vault_items, key=lambda vi: (vi.vault.kind != "personal", vi.vault.name.lower())):
        if vi.vault_id in roles:
            out.append({"id": vi.vault_id, "name": vi.vault.name, "kind": vi.vault.kind, "role": roles[vi.vault_id],
                        "note": vi.note, "added_at": vi.added_at.isoformat() if vi.added_at else None})
    return out


def savers(reel: Reel) -> list[int]:
    """Users who put the reel in a vault, earliest first (the first is the 'primary' saver whose note, profile and
    collections guide the understand step)."""
    out: list[int] = []
    for vi in sorted(reel.vault_items, key=lambda vi: (vi.added_at is None, vi.added_at, vi.vault_id)):
        if vi.added_by is not None and vi.added_by not in out:
            out.append(vi.added_by)
    return out


def shared_contexts(reel: Reel) -> list[dict]:
    """Contexts of the shared vaults holding the reel (background for the understand step)."""
    return [{"name": vi.vault.name, "context": vi.vault.context.strip()} for vi in reel.vault_items
            if vi.vault.kind == "shared" and (vi.vault.context or "").strip()]


def vault_context(session: Session, scope: Scope) -> dict | None:
    """{name, context} when the scope is one vault with a context (Ask includes it in the system prompt)."""
    if scope.vault_id is None:
        return None
    v = session.get(Vault, scope.vault_id)
    if v is None or not (v.context or "").strip():
        return None
    return {"name": v.name, "context": v.context.strip()}


def instance_owner_id(session: Session) -> int | None:
    return session.scalar(select(User.id).where(User.role == "owner").order_by(User.id).limit(1))


def create_user(session: Session, name: str, role: str = "member", email: str | None = None) -> User:
    u = User(name=name.strip()[:80] or "Member", role=role, email=email)
    session.add(u)
    session.flush()
    personal_vault(session, u.id)
    return u
