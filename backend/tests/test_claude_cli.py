import json
import subprocess
from pathlib import Path

import pytest

from app.ai import claude_cli
from app.ai.claude_cli import ClaudeError, build_args, run_structured, stream_text


def test_args_are_locked_down_without_tools():
    args = build_args(model="haiku", system="sys", schema=None, stream=False)
    assert args[:2] == ["claude", "-p"]
    for flag in ["--strict-mcp-config", "--no-session-persistence"]:
        assert flag in args
    assert args[args.index("--mcp-config") + 1] == '{"mcpServers":{}}'
    assert args[args.index("--setting-sources") + 1] == ""
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--permission-mode") + 1] == "dontAsk"
    assert args[args.index("--model") + 1] == "haiku"
    assert args[args.index("--system-prompt") + 1] == "sys"


def test_images_go_inline_with_no_tools(monkeypatch, tmp_path):
    (tmp_path / "f1.jpg").write_bytes(b"\xff\xd8jpeg")
    (tmp_path / "f2.png").write_bytes(b"\x89PNG")
    seen = {}

    def fake_run(args, **kw):
        seen.update(kw, args=args)
        result = {"type": "result", "is_error": False, "subtype": "success", "structured_output": {"ok": True}}
        return _Done('{"type":"system"}\n' + json.dumps(result) + "\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    out = run_structured("describe f1.jpg", {"type": "object"}, model="sonnet", system="s", cwd=tmp_path,
                         images=[tmp_path / "f1.jpg", tmp_path / "f2.png"])
    assert out == {"ok": True}
    args = seen["args"]
    assert args[args.index("--tools") + 1] == "" and "--allowedTools" not in args
    assert args[args.index("--input-format") + 1] == "stream-json"
    content = json.loads(seen["input"])["message"]["content"]
    assert [c["type"] for c in content] == ["text", "image", "text", "image", "text"]
    assert content[0]["text"] == "f1.jpg" and content[1]["source"]["media_type"] == "image/jpeg"
    assert content[3]["source"]["media_type"] == "image/png" and content[-1]["text"] == "describe f1.jpg"


class _Done:
    def __init__(self, stdout, returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def test_run_structured_returns_structured_output(monkeypatch, tmp_path):
    seen = {}

    def fake_run(args, **kw):
        seen.update(kw, args=args)
        return _Done(json.dumps({"is_error": False, "subtype": "success", "structured_output": {"a": 1}}))

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert run_structured("hello", {"type": "object"}, model="haiku", system="s", cwd=tmp_path) == {"a": 1}
    assert seen["input"] == "hello" and seen["cwd"] == tmp_path and seen["timeout"] == 300


@pytest.mark.parametrize("done", [
    _Done("", returncode=1, stderr="boom"),
    _Done(json.dumps({"is_error": True, "subtype": "error", "result": "rate limited"})),
    _Done(json.dumps({"is_error": False, "subtype": "success", "result": "x"})),  # no structured output
    _Done("not json"),
])
def test_run_structured_errors(monkeypatch, tmp_path, done):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: done)
    with pytest.raises(ClaudeError):
        run_structured("p", {}, model="haiku", system="s", cwd=tmp_path)


def test_run_structured_timeout(monkeypatch, tmp_path):
    def slow(*a, **k):
        raise subprocess.TimeoutExpired("claude", 1)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(ClaudeError, match="timed out"):
        run_structured("p", {}, model="haiku", system="s", cwd=tmp_path)


class _FakePopen:
    def __init__(self, lines, returncode=0):
        self.stdout = iter(line + "\n" for line in lines)
        self.stdin = _Sink()
        self.stderr = iter([])
        self.returncode = returncode

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        pass


class _Sink:
    def write(self, s): self.data = s
    def close(self): pass


def _delta(text):
    return json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
                                                         "delta": {"type": "text_delta", "text": text}}})


def test_stream_text_yields_deltas(monkeypatch, tmp_path):
    lines = [json.dumps({"type": "system"}), _delta("Hello "), _delta("world"),
             json.dumps({"type": "result", "is_error": False, "result": "Hello world"})]
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakePopen(lines))
    assert "".join(stream_text("q", model="sonnet", system="s", cwd=tmp_path)) == "Hello world"


def test_stream_text_error_result(monkeypatch, tmp_path):
    lines = [json.dumps({"type": "result", "is_error": True, "result": "usage limit"})]
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakePopen(lines))
    with pytest.raises(ClaudeError, match="usage limit"):
        list(stream_text("q", model="sonnet", system="s", cwd=tmp_path))


def test_stream_kills_process_when_closed_early(monkeypatch, tmp_path):
    lines = [_delta("a"), _delta("b"), json.dumps({"type": "result", "is_error": False})]
    proc = _FakePopen(lines)
    proc.killed = False
    proc.kill = lambda: setattr(proc, "killed", True)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: proc)
    gen = stream_text("q", model="sonnet", system="s", cwd=tmp_path)
    assert next(gen) == "a"
    gen.close()
    assert proc.killed
