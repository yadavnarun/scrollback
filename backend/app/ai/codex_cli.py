"""The `codex-cli` provider: OpenAI's Codex CLI (`codex exec`) with the user's ChatGPT login.

Runs read-only (`--sandbox read-only`), ephemeral (no saved session), in an empty temp folder so it can't see this
repo or the library. JSON schema is enforced natively with `--output-schema`; images are attached with `-i`.
"""
import json
import tempfile
from pathlib import Path

from app.ai.base import Capabilities, CliProvider, image_note, with_system


class CodexCliProvider(CliProvider):
    name = "codex-cli"
    label = "OpenAI Codex CLI"
    capabilities = Capabilities(schema="native", images="native", streaming="once")
    default_models = {"pipeline": None, "ask": None, "fast": None}  # None = Codex's configured default model
    bin_setting = "codex_bin"
    install_hint = "Install the Codex CLI (`npm i -g @openai/codex` or `brew install codex`), run `codex login`, or set CODEX_BIN."
    login_hint = "run `codex login` (Sign in with ChatGPT)"

    def build_args(self, *, model: str | None, images: list[Path], schema_file: Path | None, out_file: Path,
                   prompt: str) -> list[str]:
        args = [self.bin, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", "--color", "never"]
        if model:
            args += ["-m", model]
        if images:
            args += ["-i", ",".join(str(Path(p).resolve()) for p in images)]
        if schema_file is not None:
            args += ["--output-schema", str(schema_file)]
        args += ["-o", str(out_file), prompt]
        return args

    def _call(self, prompt: str, *, model, system, images, schema, timeout) -> str:
        with tempfile.TemporaryDirectory(prefix="scrollback-codex-") as tmp:
            tmp = Path(tmp)
            schema_file = None
            if schema is not None:
                schema_file = tmp / "schema.json"
                schema_file.write_text(json.dumps(schema))
            out_file = tmp / "out.txt"
            args = self.build_args(model=model, images=images, schema_file=schema_file, out_file=out_file,
                                   prompt=with_system(system, prompt) + image_note(images))
            work = tmp / "work"
            work.mkdir()
            done = self.run(args, cwd=work, timeout=timeout)
            text = out_file.read_text() if out_file.exists() else ""
            if done.returncode != 0 or not text.strip():
                raise self.fail(done)
            return text

    def _structured_once(self, prompt, schema, *, model, system, images, timeout):
        return self._call(prompt, model=model, system=system, images=images, schema=schema, timeout=timeout)

    def stream(self, prompt, *, task, system, timeout=None, model=None):
        yield self._call(prompt, model=self.model_for(task, model), system=system, images=[], schema=None,
                         timeout=self.timeout(timeout)).strip()
