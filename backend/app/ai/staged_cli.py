"""Shared plumbing for CLIs that take the prompt as `-p`, print a JSON envelope, and have no system-prompt flag.

Each call runs in a fresh empty temp folder holding only copies of the item's images, so the CLI's own file tools
(if any are allowed) can't see the library, cookies or this repo.
"""
import json
import tempfile
from pathlib import Path

from app.ai.base import CliProvider, envelope_text, json_instructions, stage_images, with_system


class StagedCliProvider(CliProvider):
    native_schema = False  # True if build_args passes the schema file to the CLI

    def build_args(self, *, prompt: str, model: str | None, schema_file: Path | None,
                   images: list[Path]) -> list[str]:
        raise NotImplementedError

    def image_text(self, images: list[Path]) -> str:
        return ""

    def _call(self, prompt, *, model, system, images, schema, timeout) -> dict | str:
        with tempfile.TemporaryDirectory(prefix=f"scrollback-{self.name}-") as tmp:
            tmp = Path(tmp)
            work = tmp / "work"
            work.mkdir()
            staged = stage_images(images, work)
            schema_file = None
            if schema is not None and self.native_schema:
                schema_file = tmp / "schema.json"
                schema_file.write_text(json.dumps(schema))
            full = with_system(system, prompt) + self.image_text(staged)
            if schema is not None and not self.native_schema:
                full += json_instructions(schema)
            done = self.run(self.build_args(prompt=full, model=model, schema_file=schema_file, images=staged),
                            cwd=work, timeout=timeout)
            if done.returncode != 0 and not (done.stdout or "").strip():
                raise self.fail(done)
            try:
                out = envelope_text(done.stdout)
            except ValueError as e:
                raise self.fail_text(f"{e}\n{done.stderr or ''}") from e
            if done.returncode != 0 and not isinstance(out, dict):
                raise self.fail(done)
            if isinstance(out, str) and not out.strip():
                raise self.fail(done)
            return out

    def _structured_once(self, prompt, schema, *, model, system, images, timeout):
        return self._call(prompt, model=model, system=system, images=images, schema=schema, timeout=timeout)

    def stream(self, prompt, *, task, system, timeout=None, model=None):
        out = self._call(prompt, model=self.model_for(task, model), system=system, images=[], schema=None,
                         timeout=self.timeout(timeout))
        yield out.strip() if isinstance(out, str) else str(out)
