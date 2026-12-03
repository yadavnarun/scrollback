"""The `gemini-cli` provider: Google's Gemini CLI, for Gemini API-key / Vertex / enterprise (Code Assist) users.

`gemini -p … -m … -o json` prints `{"response": …}`. There is no schema flag, so the schema goes in the prompt and
the reply is extracted and validated (one repair retry). Images are passed as `@file` references, which the CLI
inlines into the request.
"""
from app.ai.base import Capabilities, at_refs
from app.ai.staged_cli import StagedCliProvider


class GeminiCliProvider(StagedCliProvider):
    name = "gemini-cli"
    label = "Gemini CLI"
    capabilities = Capabilities(schema="prompt", images="path", streaming="once")
    default_models = {"pipeline": None, "ask": None, "fast": None}  # None = the CLI's default (auto) model
    bin_setting = "gemini_bin"
    install_hint = "Install the Gemini CLI (`npm i -g @google/gemini-cli`), set GEMINI_API_KEY (or sign in), or set GEMINI_BIN."
    login_hint = "set GEMINI_API_KEY / GOOGLE_API_KEY, or run `gemini` once and choose an auth method"

    def image_text(self, images):
        return at_refs(images)

    def build_args(self, *, prompt, model, schema_file, images):
        args = [self.bin, "-p", prompt, "-o", "json"]
        if model:
            args += ["-m", model]
        return args
