"""Writing scrollback.yaml from the app: merge a patch into the file, keeping its comments and layout (ruamel.yaml
round-trip), validate the result, keep the previous version as scrollback.yaml.bak, and replace the file atomically.
"""
from __future__ import annotations

import io
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from app.config import BACKEND_DIR, ConfigError, config_path, read_yaml, validate_file_data

HEADER = """\
# yaml-language-server: $schema={schema}
# Scrollback configuration. Precedence: built-in defaults < this file < backend/.env < environment variables.
# Secrets (APP_TOKEN, API keys, DATABASE_URL, …) stay in backend/.env. Every option: scrollback.example.yaml and
# docs/configuration.md. Edited by Settings › Pipeline too (comments are kept; the previous version is in .bak).
"""


class ConflictError(Exception):
    """The file changed since the caller read it."""


def _yaml():
    from ruamel.yaml import YAML

    y = YAML()  # round-trip: keeps comments, key order, flow style
    y.preserve_quotes = True
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 120
    return y


def schema_ref(path: Path) -> str:
    """./scrollback.schema.json next to the default file; an absolute path for a config kept elsewhere."""
    schema = BACKEND_DIR / "scrollback.schema.json"
    if path.resolve().parent == schema.parent:
        return "./scrollback.schema.json"
    return str(schema)


def stamp(path: Path | None = None) -> str:
    """A version tag for optimistic concurrency (changes whenever the file does)."""
    p = path or config_path()
    try:
        st = p.stat()
        return f"{st.st_mtime_ns}-{st.st_size}"
    except OSError:
        return "missing"


def _apply(doc, patch: dict, path: str = "") -> None:
    """Merge `patch` into the ruamel mapping `doc`: dicts recurse, None removes the key, anything else is set."""
    from ruamel.yaml.comments import CommentedMap

    for key, value in patch.items():
        where = f"{path}.{key}" if path else key
        if value is None:
            if key in doc:
                del doc[key]
            continue
        if isinstance(value, dict):
            cur = doc.get(key)
            if not isinstance(cur, dict):
                cur = CommentedMap()
                doc[key] = cur
            _apply(cur, value, where)
            if len(cur) == 0:
                del doc[key]
        else:
            doc[key] = value


def _plain(node: Any) -> Any:
    if isinstance(node, dict):
        return {str(k): _plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_plain(v) for v in node]
    return node


def render_patched(patch: dict, path: Path | None = None) -> tuple[str, dict]:
    """The new file text and its plain data after applying `patch` (nothing written)."""
    from ruamel.yaml.comments import CommentedMap

    path = path or config_path()
    y = _yaml()
    if path.exists() and path.read_text().strip():
        read_yaml(path)  # a clear error if the current file is broken
        doc = y.load(path.read_text())
        if doc is None:
            doc = CommentedMap()
        header = ""
    else:
        doc = CommentedMap()
        header = HEADER.format(schema=schema_ref(path))
    _apply(doc, patch)
    buf = io.StringIO()
    if len(doc):
        y.dump(doc, buf)
    text = header + buf.getvalue()
    return text, _plain(doc)


def write_patch(patch: dict, expected_stamp: str | None = None, path: Path | None = None) -> Path:
    """Validate and write. Raises ConfigError (invalid result) or ConflictError (file changed meanwhile)."""
    path = path or config_path()
    if expected_stamp is not None and expected_stamp != stamp(path):
        raise ConflictError("scrollback.yaml changed since you opened this page. Reload and try again.")
    text, data = render_patched(patch, path)
    validate_file_data(data, path.name)
    from app.config import Settings

    try:  # full validation incl. cross-field rules (required steps, known kinds), as the file would load
        Settings(**data)
    except Exception as e:  # noqa: BLE001
        from pydantic import ValidationError

        from app.config import _format_errors

        if isinstance(e, ValidationError):
            raise ConfigError(f"{path.name} would be invalid:\n  " + "\n  ".join(_format_errors(e))) from e
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path
