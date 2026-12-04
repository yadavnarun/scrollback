from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth, require_owner
from app.config import Settings, get_settings
from app.db import get_session
from app.backup import last_backup
from app.jobs import worker_alive
from app.models import Reel, User
from app.vaults import resolve_scope, visible
from app.storage import Storage

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


def _ai_status() -> dict:
    """Active provider, model per task, capabilities and a cheap health check (binary found / key present)."""
    from app.ai import ProviderError, available_providers, get_provider

    try:
        status = get_provider().describe()
    except ProviderError as e:
        status = {"provider": e.provider, "label": e.provider, "ok": False, "detail": str(e), "health": None,
                  "capabilities": None, "models": {}}
    except Exception as e:  # noqa: BLE001 — a broken plugin must not take down the settings page
        status = {"provider": get_settings().ai_provider, "label": None, "ok": False,
                  "detail": f"Couldn't load the AI provider: {e}", "health": None, "capabilities": None, "models": {}}
    status["available"] = available_providers()
    return status


@router.get("/settings")
def get_app_settings(settings: Settings = Depends(get_settings)):
    cookies = Storage(settings.data_dir).cookies_path
    updated = datetime.fromtimestamp(cookies.stat().st_mtime, tz=timezone.utc).isoformat() if cookies.exists() else None
    ai = _ai_status()
    models = ai.get("models") or {}
    return {"cookies_uploaded": cookies.exists(), "cookies_updated_at": updated,
            "ai": ai,
            # Kept for older frontends: now means "the configured AI provider looks ready", whichever it is.
            "claude_cli_available": bool(ai["ok"]),
            "reddit_configured": bool(settings.reddit_client_id and settings.reddit_client_secret),
            "last_backup": last_backup(settings.data_dir),
            "models": {**{t: models.get(t) or "default" for t in ("pipeline", "ask", "fast")},
                       "whisper": settings.whisper_model}}


@router.put("/settings/cookies")
async def upload_cookies(file: UploadFile = File(...), settings: Settings = Depends(get_settings),
                         owner: User = Depends(require_owner)):
    data = (await file.read())[:1_000_000]
    text = data.decode("utf-8", errors="replace")
    if "instagram.com" not in text or "\t" not in text:
        raise HTTPException(status_code=422, detail="That isn't a Netscape-format cookies.txt containing instagram.com cookies.")
    path = Storage(settings.data_dir).cookies_path
    path.write_text(text)
    path.chmod(0o600)
    return {"ok": True}


@router.get("/stats")
def stats(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    sc = resolve_scope(session, user, scope)
    counts = dict(session.execute(select(Reel.status, func.count()).where(visible(sc)).group_by(Reel.status)).all())
    return {"total": sum(counts.values()), "ready": counts.get("ready", 0),
            "processing": counts.get("processing", 0) + counts.get("queued", 0), "failed": counts.get("failed", 0),
            "worker_alive": worker_alive(get_settings().data_dir)}
