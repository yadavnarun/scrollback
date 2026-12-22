import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

from app import auth
from app.api import (ask, browse, creators, digests, export, collections, media, practice, push, reels, review, search, settings,
                     tidy, topics)
from app.config import get_settings
from app.deps import get_embedder, get_reranker


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    @app.post("/share-target")
    async def share_target(request: Request):
        """Used only before the service worker is installed: pass links on; files need the SW."""
        form = await request.form()
        fields = {k: str(form.get(k)) for k in ("title", "text", "url") if form.get(k)}
        return RedirectResponse("/share?" + urlencode(fields), status_code=303)

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(("api/", "media/")):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            no_cache = candidate.name in ("sw.js", "index.html", "manifest.webmanifest", "Scrollback.shortcut")
            headers = {"Cache-Control": "no-cache"} if no_cache else {"Cache-Control": "public, max-age=31536000, immutable"}
            # the signed iOS Shortcut: a binary download that iOS hands to the Shortcuts app
            media = "application/octet-stream" if candidate.suffix == ".shortcut" else None
            return FileResponse(candidate, headers=headers, media_type=media)
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})


class CompressText:
    """Gzip for the API's JSON and the app's own files: much less to send through a tunnel from a home connection.
    Media is left alone (already compressed, and video needs byte ranges)."""

    def __init__(self, app):
        from starlette.middleware.gzip import GZipMiddleware

        self.app, self.gzip = app, GZipMiddleware(app, minimum_size=1000, compresslevel=5)

    async def __call__(self, scope, receive, send):
        zipped = scope["type"] == "http" and scope["path"].startswith(("/api/", "/assets/")) \
            and not scope["path"].endswith(".zip")
        await (self.gzip if zipped else self.app)(scope, receive, send)


def warm_up_models() -> threading.Thread:
    """Load the search models in the background so the first search after a restart isn't slow."""
    def run():
        try:
            get_embedder().embed(["warm up"], kind="query")
            get_reranker().score("warm up", ["warm up"])
        except Exception:  # noqa: BLE001 — loads lazily on first use instead
            logging.getLogger("reel.api").exception("model warm-up failed")
    t = threading.Thread(target=run, name="warm-up", daemon=True)
    t.start()
    return t


def create_app() -> FastAPI:
    if get_settings().app_token in ("", "change-me"):
        raise RuntimeError("Set APP_TOKEN in backend/.env (deploy/run.sh creates one) — refusing to start with the default.")
    if get_settings().session_secret in ("", "change-me-too"):
        # Session cookies are signed with it: the public default would let anyone forge a sign-in.
        raise RuntimeError("Set SESSION_SECRET in backend/.env to a long random string (deploy/run.sh creates one) — "
                           "refusing to start with the default.")
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from app.search_models import sync_at_startup

        sync_at_startup()  # which embedding model / reranker this install uses, before anything embeds a query
        if os.environ.get("REEL_WARMUP", "1") == "1":
            warm_up_models()  # background thread; the API serves immediately
        yield

    app = FastAPI(title="Scrollback", lifespan=lifespan)
    app.add_middleware(CompressText)
    for module in (auth, reels, topics, settings, media, search, ask, review, browse, tidy, digests, practice, push, creators, export, collections):
        app.include_router(module.router)
    from app.api.today import router as today_router; app.include_router(today_router)  # noqa: E702
    from app.api.learning import router as learning_router; app.include_router(learning_router)  # noqa: E702
    from app.api.config import router as config_router; app.include_router(config_router)  # noqa: E702
    from app.api.members import router as members_router; app.include_router(members_router)  # noqa: E702
    from app.api.vaults import router as vaults_router; app.include_router(vaults_router)  # noqa: E702
    from app.api.research import router as research_router; app.include_router(research_router)  # noqa: E702
    from app.api.graph import router as graph_router; app.include_router(graph_router)  # noqa: E702
    from app.api.imports import router as imports_router; app.include_router(imports_router)  # noqa: E702
    from app.api.sample import router as sample_router; app.include_router(sample_router)  # noqa: E702
    dist = get_settings().frontend_dist
    if (dist / "index.html").exists():
        _mount_frontend(app, dist)
    return app


app = create_app()
