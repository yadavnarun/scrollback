# AI providers

Scrollback sends every AI call (understanding a saved item, craft notes, quality checks, Ask, topic write-ups,
query planning, …) through one small interface in `backend/app/ai/`. You choose which AI does the work with
`ai.provider` in `backend/scrollback.yaml` (or Settings › Pipeline & AI in the app; no restart needed), or the older
`AI_PROVIDER` in `backend/.env`. The `AI_*` variables below map to the `ai:` section — see
[configuration.md](configuration.md). API keys always stay in `backend/.env` on a Mac, or `.env` next to
`docker-compose.yml` in Docker. The examples below say `backend/.env`; in Docker put the same lines in `.env` and run
`docker compose up -d`.

| `AI_PROVIDER` | What it uses | You pay with |
|---|---|---|
| `claude-cli` (default on a Mac) | Claude Code CLI (`claude`) | Your Claude Pro / Max plan (or Claude Code's own API login) |
| `codex-cli` | OpenAI Codex CLI (`codex exec`) | Your ChatGPT Plus / Pro / Business plan |
| `antigravity-cli` | Google Antigravity CLI (`agy`) | Free Google account, or Google AI Pro / Ultra |
| `gemini-cli` | Gemini CLI (`gemini`) | A Gemini API key, Vertex AI, or Gemini Code Assist (enterprise) |
| `copilot-cli` | GitHub Copilot CLI (`copilot`) | Your GitHub Copilot plan (premium-request quota) |
| `api` | Any model via [LiteLLM](https://docs.litellm.ai/docs/providers): OpenAI, Anthropic, Gemini, Azure OpenAI, Azure AI Foundry, GitHub Models, Ollama, … | Per-token API billing (Ollama: free, local) |

The CLI providers aren't in the Docker image, so in Docker the default is `api`; to use a CLI there anyway, see
[self-hosting.md](self-hosting.md#ai-providers).

The CLI providers run the **unmodified official binary** with **your own login**. Scrollback never sees or stores
your credentials; it just runs the CLI the way you would in a terminal.

## Models per task

Scrollback asks for three kinds of work:

| Task | Used for | Suggested |
|---|---|---|
| `pipeline` | Understanding each saved item (with its frames), craft notes | Your strongest vision model |
| `ask` | Ask answers, topic "What you know", creator analysis, your profile | Strong, good writer |
| `fast` | Query planning, Hinglish translation, links between items, topic tidy-up, fact checks, Deeper notes | Small and cheap |

Which model is used for a task, first match wins:

1. `AI_MODEL_PIPELINE` / `AI_MODEL_ASK` / `AI_MODEL_FAST`
2. `AI_MODEL` (one model for everything)
3. `claude-cli` only: the older `CLAUDE_MODEL_PIPELINE` / `CLAUDE_MODEL_ASK` / `CLAUDE_MODEL_FAST` (still supported)
4. The provider's default: `claude-cli` uses `sonnet` / `sonnet` / `haiku`; the other CLIs use **whatever model the
   CLI itself is configured to use** (no `--model` flag is passed); `api` has no default and needs `AI_MODEL`.

Other settings:

| Variable | Default | Meaning |
|---|---|---|
| `AI_TIMEOUT_S` | `CLAUDE_TIMEOUT_S` (300) | Seconds before one AI call is abandoned |
| `CLAUDE_BIN`, `CODEX_BIN`, `AGY_BIN`, `GEMINI_BIN`, `COPILOT_BIN` | `claude`, `codex`, `agy`, `gemini`, `copilot` | Path to the CLI, if it isn't on the service's `PATH` |
| `AI_API_BASE` | unset | `api` only: a custom endpoint (remote Ollama, an OpenAI-compatible server) |

Settings → **AI** in the app (`GET /api/settings`, field `ai`) shows the active provider, the model for each task,
what it supports, and a health check (binary found / API key present). Sign-in for the CLIs is only checked on the
first real call; if it fails, the item's error says exactly what to run.

> **launchd / background services** don't load your shell profile, so a CLI installed with npm or Homebrew may not
> be on their `PATH`. If Settings says the binary isn't found, set `CODEX_BIN=/opt/homebrew/bin/codex` (etc.) to
> the output of `which codex`.

## What each provider supports

| Provider | JSON schema | Images (frames, contact sheets) | Ask streaming |
|---|---|---|---|
| `claude-cli` | Native (`--json-schema`) | Yes: sent inline with the message, so Claude sees every frame in one turn | Token by token |
| `codex-cli` | Native (`--output-schema`) | Yes: attached with `-i` | Whole answer at once |
| `antigravity-cli` | Native (`--json-schema`), validated | Passed as `@file` references (no image flag is documented) | Whole answer at once |
| `gemini-cli` | In the prompt, then validated | Passed as `@file` references | Whole answer at once |
| `copilot-cli` | In the prompt, then validated | Yes: `--attachment` | Whole answer at once |
| `api` | Via [instructor](https://python.useinstructor.com/): native strict `json_schema` when LiteLLM says the model supports it, else JSON mode with the schema in the system prompt (fenced JSON if the backend rejects `response_format`), then validated | Yes, as base64 data URLs, if the model supports vision (else text only, with a log warning) | Token by token |

Prompt caching (`api` with Claude models on Anthropic, Bedrock, Vertex AI or Azure AI): the system message — the
instructions, and the schema in JSON mode — is marked as a cache breakpoint, so repeated calls of the same kind read
it from Anthropic's cache instead of paying for it again. Prompts under the model's minimum (about 1–2k tokens) just
aren't cached. Other backends get no markers (OpenAI, Gemini and DeepSeek cache long prefixes automatically).

Every reply is checked against the JSON schema. If it doesn't match, Scrollback asks once more with the error
("repair retry"); if that also fails, the item fails with a "try a stronger model" message and can be retried.

Safety: reel text is untrusted. Every provider runs without MCP servers, user settings or saved sessions where the
CLI allows it, with no shell or write tools (`claude-cli` gets no tools at all: images go inline), and (for every other CLI) in a fresh empty temp folder that holds only copies of that item's images, never your library, cookies or
this repo.

## Copy-paste `.env` examples

### Claude Code subscription (default)

```bash
AI_PROVIDER=claude-cli
# optional (the older CLAUDE_MODEL_* names also work):
AI_MODEL_PIPELINE=sonnet
AI_MODEL_ASK=sonnet
AI_MODEL_FAST=haiku
```

Setup: install [Claude Code](https://claude.com/claude-code), run `claude` once and sign in.

### ChatGPT subscription via Codex CLI

```bash
AI_PROVIDER=codex-cli
# optional: leave unset to use the model Codex is configured with (~/.codex/config.toml)
# AI_MODEL_PIPELINE=gpt-5-codex
# AI_MODEL_FAST=gpt-5-codex-mini
# CODEX_BIN=/opt/homebrew/bin/codex
```

Setup: `npm i -g @openai/codex` (or `brew install codex`), then `codex login` and choose **Sign in with ChatGPT**.
Calls run as `codex exec --sandbox read-only --skip-git-repo-check --ephemeral --output-schema … -o …`.
Usage counts against your ChatGPT plan's Codex limits; heavy back-fills can hit the 5-hour window.

### Google account (free / AI Pro / Ultra) via Antigravity CLI

```bash
AI_PROVIDER=antigravity-cli
# optional: leave unset for agy's default model
# AI_MODEL=<model slug from `agy --help` / its model list>
# AGY_BIN=/opt/homebrew/bin/agy
```

Setup: install the Antigravity CLI, run `agy` once and sign in with Google. The free tier has tight daily limits;
AI Pro / Ultra raise them.

### Gemini API key / Vertex / enterprise via Gemini CLI

```bash
AI_PROVIDER=gemini-cli
GEMINI_API_KEY=...            # or sign in once by running `gemini`
# AI_MODEL_PIPELINE=gemini-2.5-pro
# AI_MODEL_FAST=gemini-2.5-flash
```

Setup: `npm i -g @google/gemini-cli`. For Vertex AI set `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT`
and `GOOGLE_CLOUD_LOCATION` too. Credential-looking entries in `backend/.env` (names ending in `_API_KEY`, `_TOKEN`,
or starting with `GOOGLE_`, `AZURE_`, `VERTEX`, …) are passed on to the CLI's environment.

### GitHub Copilot subscription via Copilot CLI

```bash
AI_PROVIDER=copilot-cli
# AI_MODEL=claude-sonnet-4.5   # any model your Copilot plan offers; unset = Copilot's default
```

Setup: `npm i -g @github/copilot`, run `copilot` and `/login` (or set `GH_TOKEN` to a token with Copilot access).
Each call uses premium requests from your plan, multiplied by the model's rate. Shell and write tools are denied
(`--deny-tool shell --deny-tool write`, never `--allow-all-tools`).

### APIs via LiteLLM (`AI_PROVIDER=api`)

Keys use each vendor's standard variable name. They can go in `backend/.env`; Scrollback copies credential-looking
entries from there into its own process environment for LiteLLM (never overriding real environment variables, and
never the app's own settings such as `APP_TOKEN`).

OpenAI:
```bash
AI_PROVIDER=api
OPENAI_API_KEY=sk-...
AI_MODEL_PIPELINE=openai/gpt-4.1
AI_MODEL_ASK=openai/gpt-4.1
AI_MODEL_FAST=openai/gpt-4.1-mini
```

Anthropic API (pay-per-token; for a Claude subscription use `claude-cli` instead):
```bash
AI_PROVIDER=api
ANTHROPIC_API_KEY=sk-ant-...
AI_MODEL_PIPELINE=anthropic/claude-sonnet-4-5
AI_MODEL_ASK=anthropic/claude-sonnet-4-5
AI_MODEL_FAST=anthropic/claude-haiku-4-5
```

Google Gemini API:
```bash
AI_PROVIDER=api
GEMINI_API_KEY=...
AI_MODEL_PIPELINE=gemini/gemini-2.5-pro
AI_MODEL_FAST=gemini/gemini-2.5-flash
AI_MODEL_ASK=gemini/gemini-2.5-pro
```

Azure OpenAI (model name = your deployment name):
```bash
AI_PROVIDER=api
AZURE_API_KEY=...
AZURE_API_BASE=https://<resource>.openai.azure.com
AZURE_API_VERSION=2024-10-21
AI_MODEL=azure/<deployment-name>
```

Azure AI Foundry (serverless models):
```bash
AI_PROVIDER=api
AZURE_AI_API_KEY=...
AZURE_AI_API_BASE=https://<endpoint>.services.ai.azure.com/models
AI_MODEL=azure_ai/<model>
```

GitHub Models (free tier with a GitHub token, rate-limited):
```bash
AI_PROVIDER=api
GITHUB_API_KEY=ghp_...        # a token with the models:read permission
AI_MODEL=github/gpt-4.1-mini
```

Ollama (local, free, private; pick a vision model such as `llama3.2-vision` or `qwen2.5vl` for the pipeline):
```bash
AI_PROVIDER=api
AI_MODEL_PIPELINE=ollama/qwen2.5vl
AI_MODEL_ASK=ollama/llama3.1
AI_MODEL_FAST=ollama/llama3.1
# AI_API_BASE=http://localhost:11434   # default; set it for a remote Ollama
```

Small local models often struggle with the large `pipeline` schema; the repair retry helps, but expect more failed
items than with a frontier model.

Not built in, on purpose: a Claude **Agent SDK** subscription provider. Anthropic requires products built on the
Agent SDK to use API keys, so Claude subscribers use `claude-cli` and Claude API users use `api` with `anthropic/…`.

## Writing a provider plugin

A provider is any class that takes the app `Settings` and implements `app.ai.base.Provider`:

```python
structured(prompt, schema, *, task, system, images=(), timeout=None, model=None) -> dict
stream(prompt, *, task, system, timeout=None, model=None) -> Iterator[str]
model_for(task, override=None) -> str | None
health() -> Health
name: str
capabilities: Capabilities
```

The easiest route is to subclass `BaseProvider` and implement only `_structured_once` (return a dict or the raw
reply text) and `stream`. You get model resolution from `AI_MODEL*`, timeouts, JSON extraction, schema validation
with one repair retry, and the Settings-page status for free. For a CLI, subclass `CliProvider` (binary lookup,
`--version` health check, timeouts, login / rate-limit error messages) or `StagedCliProvider`
(`app/ai/staged_cli.py`: isolated temp folder with copies of the images, JSON-envelope parsing, schema-in-prompt).

A minimal package, `scrollback-provider-echo`:

```toml
# pyproject.toml
[project]
name = "scrollback-provider-echo"
version = "0.1.0"
dependencies = ["httpx"]

[project.entry-points."scrollback.providers"]
my-llm = "scrollback_provider_echo:MyLLMProvider"
```

```python
# scrollback_provider_echo/__init__.py
import httpx

from app.ai.base import BaseProvider, Capabilities, Health, json_instructions


class MyLLMProvider(BaseProvider):
    name = "my-llm"
    label = "My LLM server"
    capabilities = Capabilities(schema="prompt", images="none", streaming="once")
    default_models = {"pipeline": "big", "ask": "big", "fast": "small"}

    URL = "http://localhost:9000/generate"

    def _structured_once(self, prompt, schema, *, model, system, images, timeout):
        r = httpx.post(self.URL, timeout=timeout, json={
            "model": model, "system": system, "prompt": prompt + json_instructions(schema)})
        r.raise_for_status()
        return r.json()["text"]  # raw text is fine: the base class extracts, validates and repairs it

    def stream(self, prompt, *, task, system, timeout=None, model=None):
        r = httpx.post(self.URL, timeout=self.timeout(timeout), json={
            "model": self.model_for(task, model), "system": system, "prompt": prompt})
        r.raise_for_status()
        yield r.json()["text"]

    def health(self):
        return Health(ok=True, detail="ready")
```

Add it to Scrollback's environment and select it:

```bash
cd backend && uv add scrollback-provider-echo   # or: uv add ../path/to/plugin
echo 'AI_PROVIDER=my-llm' >> .env
```

Use `uv add`, not `uv pip install`: `deploy/run.sh` runs `uv sync` on every start, which removes packages that
aren't in `pyproject.toml`. In Docker, build an image with the plugin
([self-hosting.md](self-hosting.md#plugins)).

Rules: built-in names (`claude-cli`, `codex-cli`, `antigravity-cli`, `gemini-cli`, `copilot-cli`, `api`) can't be
taken by a plugin. Raise `app.ai.base.ProviderError(message, kind=...)` with an actionable message
(`kind` ∈ `missing_binary`, `not_logged_in`, `rate_limited`, `timeout`, `bad_output`, `config`, `error`). Treat
the prompt's content as untrusted: don't give the model tools that can write files, run commands or reach the network.

Tests: `backend/tests/test_providers.py` shows how each built-in is tested with a faked `subprocess.run` /
`litellm.completion`; no network or real CLI needed.
