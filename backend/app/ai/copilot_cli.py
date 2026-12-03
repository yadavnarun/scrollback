"""The `copilot-cli` provider: GitHub Copilot CLI with the user's Copilot subscription.

`copilot -p … -s --no-ask-user --output-format json --stream off --no-color`, with shell and write tools denied
(never `--allow-all-tools`). No schema flag: the schema goes in the prompt and the reply is validated (one repair
retry). Images are attached with `--attachment`.
"""
from app.ai.base import Capabilities, image_note
from app.ai.staged_cli import StagedCliProvider


class CopilotCliProvider(StagedCliProvider):
    name = "copilot-cli"
    label = "GitHub Copilot CLI"
    capabilities = Capabilities(schema="prompt", images="native", streaming="once")
    default_models = {"pipeline": None, "ask": None, "fast": None}  # None = Copilot's default model
    bin_setting = "copilot_bin"
    install_hint = "Install the Copilot CLI (`npm i -g @github/copilot`), run `copilot` and /login, or set COPILOT_BIN."
    login_hint = "run `copilot` in a terminal and /login (or set GH_TOKEN / GITHUB_TOKEN with Copilot access)"

    def image_text(self, images):
        return image_note(images)

    def build_args(self, *, prompt, model, schema_file, images):
        args = [self.bin, "-p", prompt, "-s", "--no-ask-user", "--output-format", "json", "--stream", "off",
                "--no-color", "--deny-tool", "shell", "--deny-tool", "write"]
        if model:
            args += ["--model", model]
        for img in images:
            args += ["--attachment", str(img)]
        return args
