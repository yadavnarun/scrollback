"""Settings › Pipeline: read and edit scrollback.yaml.

GET  /api/config  effective config (no machine settings or secrets), where each value comes from (default / yaml /
                  .env / env), the JSON Schema, the steps in order, the prompt templates, and the file's version.
PUT  /api/config  {"patch": {section: {...}}, "version": "<from GET>"}: merge into scrollback.yaml (None removes a key,
                  i.e. back to the default), validate, back up the old file (.bak), write atomically. Values set in
                  the environment / backend/.env can't be changed here (422 naming the variable).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth import require_owner

router = APIRouter(prefix="/api/config", dependencies=[Depends(require_owner)])  # instance owner only


class ConfigPatch(BaseModel):
    patch: dict
    version: str | None = None


def _leaves(d: dict, prefix: str = "") -> list[str]:
    out = []
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict) and v:
            out += _leaves(v, key)
        else:
            out.append(key)
    return out


def config_payload() -> dict:
    from app.ai import available_providers
    from app.config import (SECTIONS, config_path, config_schema, effective_config, get_settings, known_source_kinds,
                            last_reload_error, value_origins)
    from app.config_file import stamp
    from app.pipeline.registry import describe_steps
    from app.prompts import catalog

    s = get_settings()
    path = config_path()
    prompts_dir = s.prompts.resolved_dir()
    return {
        "path": str(path), "exists": path.exists(), "version": stamp(path), "error": last_reload_error(),
        "writable": (path.exists() and _writable(path)) or (not path.exists() and _writable(path.parent)),
        "sections": list(SECTIONS),
        "config": effective_config(s),
        "origins": value_origins(s),
        "schema": config_schema(),
        "steps": describe_steps(s),
        "source_kinds": known_source_kinds(),
        "providers": available_providers(),
        "prompts": {"dir": str(prompts_dir) if prompts_dir else None,
                    "dir_exists": bool(prompts_dir and prompts_dir.is_dir()), "templates": catalog()},
    }


def _writable(p) -> bool:
    import os

    return os.access(p, os.W_OK)


@router.get("")
def get_config():
    return config_payload()


@router.put("")
def put_config(body: ConfigPatch):
    from app.ai import available_providers
    from app.config import ConfigError, SECTIONS, get_settings, value_origins
    from app.config_file import ConflictError, write_patch

    patch = body.patch or {}
    bad = [k for k in patch if k not in SECTIONS]
    if bad:
        raise HTTPException(status_code=422, detail={"message": "Only these sections can be changed here: "
                                                                + ", ".join(SECTIONS), "errors": [f"{k}: unknown key" for k in bad]})
    origins = value_origins(get_settings())
    locked = []
    for leaf in _leaves(patch):
        hit = origins.get(leaf) or next((o for p, o in origins.items() if p.startswith(leaf + ".")), None)
        if hit and hit["source"] in ("env", ".env"):
            where = "backend/.env" if hit["source"] == ".env" else "the environment"
            locked.append(f"{leaf}: set by {hit.get('var')} in {where}; change it there")
    if locked:
        raise HTTPException(status_code=422, detail={"message": "Some values are set outside scrollback.yaml.", "errors": locked})
    provider = (patch.get("ai") or {}).get("provider")
    if provider and provider not in available_providers():
        raise HTTPException(status_code=422, detail={"message": "Unknown AI provider.", "errors": [
            f"ai.provider: unknown provider {provider!r} (available: {', '.join(available_providers())})"]})
    try:
        write_patch(patch, body.version)
    except ConflictError as e:
        raise HTTPException(status_code=409, detail={"message": str(e), "errors": []}) from e
    except ConfigError as e:
        lines = str(e).split("\n")
        raise HTTPException(status_code=422, detail={"message": lines[0], "errors": [x.strip() for x in lines[1:] if x.strip()]}) from e
    except OSError as e:
        raise HTTPException(status_code=500, detail={"message": f"Couldn't write the config file: {e}", "errors": []}) from e
    return config_payload()
