"""The `claude-cli` provider: the local Claude Code CLI in print mode, locked down for untrusted reel content.

Every call: no MCP servers, no user/project settings or memory, no saved session and no tools at all.
Images (a reel's keyframes) go inline in the message, each labelled with its file name, so Claude
sees them in one turn instead of reading them one tool call at a time. Reel text is untrusted
input; with no tools it cannot make Claude touch anything.

`run_structured` / `stream_text` are the original low-level functions (kept for compatibility); app code goes through
`ClaudeCliProvider` via `app.ai.get_provider()`.
"""
import base64
import json
import subprocess
from collections.abc import Iterator
from pathlib import Path

from app.ai.base import Capabilities, CliProvider, ProviderError, Task, _LOGIN, _RATE
from app.config import get_settings


class ClaudeError(ProviderError):
    def __init__(self, message: str, *, kind: str | None = None):
        low = message.lower()
        if kind is None:
            kind = ("rate_limited" if any(s in low for s in _RATE) else
                    "not_logged_in" if any(s in low for s in _LOGIN) else "error")
        if kind == "not_logged_in":
            message += " — run `claude` once in a terminal and sign in (/login)."
        super().__init__(message, kind=kind, provider="claude-cli")


_MEDIA = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}


def build_args(*, model: str, system: str, schema: dict | None, stream: bool, inline: bool = False) -> list[str]:
    args = [
        get_settings().claude_bin, "-p",
        "--model", model,
        "--system-prompt", system,
        "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
        "--setting-sources", "",
        "--no-session-persistence",
        "--permission-mode", "dontAsk",
        "--tools", "",
    ]
    if schema is not None:
        args += ["--json-schema", json.dumps(schema)]
    if inline:  # the message (text + images) arrives as one stream-json line; the answer comes back as stream-json
        args += ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    elif stream:
        args += ["--output-format", "stream-json", "--verbose", "--include-partial-messages"]
    else:
        args += ["--output-format", "json"]
    return args


def image_message(prompt: str, images: list[Path]) -> str:
    """One stream-json user message: each image preceded by its file name (prompts refer to frames by name)."""
    content: list[dict] = []
    for img in images:
        img = Path(img)
        content.append({"type": "text", "text": img.name})
        content.append({"type": "image", "source": {"type": "base64", "media_type": _MEDIA.get(img.suffix.lower(), "image/jpeg"),
                                                    "data": base64.b64encode(img.read_bytes()).decode()}})
    content.append({"type": "text", "text": prompt})
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"


def _result_line(stdout: str) -> str:
    for line in reversed(stdout.splitlines()):
        if '"type":"result"' in line.replace(" ", ""):
            return line
    return stdout


def run_structured(prompt: str, schema: dict, *, model: str, system: str, cwd: Path,
                   images: list[Path] | None = None, timeout: int | None = None) -> dict:
    inline = bool(images)
    args = build_args(model=model, system=system, schema=schema, stream=False, inline=inline)
    try:
        done = subprocess.run(args, input=image_message(prompt, images) if inline else prompt, capture_output=True,
                              text=True, cwd=cwd, timeout=timeout or get_settings().claude_timeout_s)
    except subprocess.TimeoutExpired as e:
        raise ClaudeError("Claude timed out", kind="timeout") from e
    except FileNotFoundError as e:
        raise ClaudeError("The `claude` CLI was not found. Install Claude Code and sign in.", kind="missing_binary") from e
    if done.returncode != 0 and not done.stdout.strip():
        raise ClaudeError(f"Claude CLI failed: {(done.stderr or '').strip()[-500:]}")
    try:
        data = json.loads(_result_line(done.stdout) if inline else done.stdout)
    except json.JSONDecodeError as e:
        raise ClaudeError(f"Unexpected Claude CLI output: {done.stdout[:300]}") from e
    if data.get("is_error") or data.get("subtype") != "success":
        raise ClaudeError(f"Claude error: {data.get('result') or data.get('subtype')}")
    out = data.get("structured_output")
    if not isinstance(out, dict):
        raise ClaudeError("Claude did not return structured output")
    return out


def stream_text(prompt: str, *, model: str, system: str, cwd: Path, timeout: int | None = None) -> Iterator[str]:
    args = build_args(model=model, system=system, schema=None, stream=True)
    try:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, cwd=cwd)
    except FileNotFoundError as e:
        raise ClaudeError("The `claude` CLI was not found. Install Claude Code and sign in.", kind="missing_binary") from e
    proc.stdin.write(prompt)
    proc.stdin.close()
    got_result = False
    finished = False
    try:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "stream_event":
                delta = (ev.get("event") or {}).get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    yield delta["text"]
            elif ev.get("type") == "result":
                got_result = True
                if ev.get("is_error"):
                    raise ClaudeError(f"Claude error: {ev.get('result')}")
        finished = True
    finally:
        if not finished:
            proc.kill()  # reader went away (e.g. the phone closed the answer) — don't leave Claude running
        else:
            try:
                proc.wait(timeout=timeout or get_settings().claude_timeout_s)
            except subprocess.TimeoutExpired:
                proc.kill()
    if not got_result:
        raise ClaudeError("Claude stopped without a result")


class ClaudeCliProvider(CliProvider):
    """Claude Code subscription (or its own API login). Native JSON schema, inline images, token streaming."""

    name = "claude-cli"
    label = "Claude Code CLI"
    capabilities = Capabilities(schema="native", images="native", streaming="tokens")
    default_models = {"pipeline": "sonnet", "ask": "sonnet", "fast": "haiku"}
    bin_setting = "claude_bin"
    install_hint = "Install Claude Code (https://claude.com/claude-code), run `claude` once and sign in, or set CLAUDE_BIN."
    login_hint = "run `claude` in a terminal and sign in with /login"

    def legacy_model(self, task: Task) -> str | None:
        return getattr(self.settings, f"claude_model_{task}", None)  # CLAUDE_MODEL_* still work

    def _structured_once(self, prompt, schema, *, model, system, images, timeout):
        return run_structured(prompt, schema, model=model, system=system, cwd=Path(self.settings.data_dir).resolve(),
                              images=list(images or []), timeout=timeout)

    def stream(self, prompt, *, task, system, timeout=None, model=None):
        yield from stream_text(prompt, model=self.model_for(task, model), system=system,
                               cwd=Path(self.settings.data_dir).resolve(), timeout=self.timeout(timeout))
