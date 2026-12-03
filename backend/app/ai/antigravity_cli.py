"""The `antigravity-cli` provider: Google's Antigravity CLI (`agy`), the successor to the Gemini CLI for the free
and Google AI Pro / Ultra plans.

`agy -p … --output-format json --json-schema <file> --model <slug>` prints a JSON envelope with `structured_output`
(or `response` text, which is then extracted and validated). No image flag is documented, so images are passed as
`@file` references from an isolated folder holding only those images.
"""
import logging

from app.ai.base import Capabilities, at_refs
from app.ai.staged_cli import StagedCliProvider

log = logging.getLogger("scrollback.ai")


class AntigravityCliProvider(StagedCliProvider):
    name = "antigravity-cli"
    label = "Google Antigravity CLI"
    capabilities = Capabilities(schema="native", images="path", streaming="once")
    default_models = {"pipeline": None, "ask": None, "fast": None}  # None = agy's default model
    bin_setting = "agy_bin"
    native_schema = True
    install_hint = "Install the Antigravity CLI (`agy`), sign in with your Google account, or set AGY_BIN."
    login_hint = "run `agy` once in a terminal and sign in with Google"

    def image_text(self, images):
        if images:
            log.info("antigravity-cli: passing %d image(s) as @file references", len(images))
        return at_refs(images)

    def build_args(self, *, prompt, model, schema_file, images):
        args = [self.bin, "-p", prompt, "--output-format", "json"]
        if schema_file is not None:
            args += ["--json-schema", str(schema_file)]
        if model:
            args += ["--model", model]
        return args
