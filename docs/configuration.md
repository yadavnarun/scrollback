# Configuration

Scrollback has one configuration file, `backend/scrollback.yaml`, plus `backend/.env` for secrets. You can edit the
YAML by hand or in the app under **Settings › Pipeline & AI**; both end up in the same file.

```bash
cd backend
cp scrollback.example.yaml scrollback.yaml     # every option at its default, documented; delete what you don't change
uv run python -m app.config check             # validate
uv run python -m app.config show              # every value and where it comes from (default / yaml / .env / env)
```

The file is optional: without it everything runs on the built-in defaults.

With Docker the file is `config/scrollback.yaml` next to `docker-compose.yml` (mounted at `/config`), and the
secrets go in the root `.env`; see [self-hosting.md](self-hosting.md).

## Where values come from

Lowest to highest priority:

1. built-in defaults;
2. `scrollback.yaml` (another path: `SCROLLBACK_CONFIG=/path/to/file.yaml`);
3. `backend/.env`;
4. environment variables.

Any key can be set in `.env` or the environment with a double underscore per level, e.g.
`PIPELINE__STEPS__VISUAL__MAX_KEYFRAMES=6` or `AI__MODELS__FAST=haiku`. A value set there wins over the YAML, and the
app shows it read-only ("Set by MAX_KEYFRAMES in backend/.env").

**Secrets and machine settings never go in the YAML**: `APP_TOKEN`, `SESSION_SECRET`, `DATABASE_URL`, `DATA_DIR`,
`COOKIE_SECURE`, `TIMEZONE`, `EMBED_MODEL`, `RERANK_MODEL`, `REDDIT_CLIENT_ID/SECRET` and provider API keys
(`OPENAI_API_KEY`, …) stay in `backend/.env`. Putting one in the YAML is an error. `GET /api/config` never returns them.

### Older `.env` names still work

| Old variable | Now |
|---|---|
| `AI_PROVIDER` | `ai.provider` |
| `AI_MODEL`, `AI_MODEL_PIPELINE`, `AI_MODEL_ASK`, `AI_MODEL_FAST` | `ai.models.default` / `.pipeline` / `.ask` / `.fast` |
| `AI_TIMEOUT_S` (or `CLAUDE_TIMEOUT_S`) | `ai.timeout_s` |
| `AI_API_BASE` | `ai.api_base` |
| `CLAUDE_BIN`, `CODEX_BIN`, `AGY_BIN`, `GEMINI_BIN`, `COPILOT_BIN` | `ai.bins.*` |
| `WHISPER_MODEL` | `pipeline.steps.transcribe.model` (MLX repo names such as `mlx-community/whisper-large-v3-turbo` keep working) |
| `OCR_LANGUAGES` (`en,hi` or `["en","hi"]`) | `pipeline.steps.visual.ocr_languages` |
| `MAX_KEYFRAMES` | `pipeline.steps.visual.max_keyframes` |
| `LONG_VIDEO_S` | `pipeline.long_video_s` |
| `SEARCH_MAX_DISTANCE`, `RELATED_MAX_DISTANCE`, `CONNECT_MAX_DISTANCE` | `search.max_distance`, `.related_max_distance`, `.connect_max_distance` |
| `RERANK_MIN_SCORE`, `RERANK_RELATIVE_GAP`, `RERANK_KEYWORD_FLOOR` | `search.rerank_*` |

`CLAUDE_MODEL_PIPELINE/ASK/FAST` keep working for `claude-cli` (env only). Code and plugins that read the old flat
attributes (`settings.max_keyframes`, `settings.ai_provider`, …) keep working too.

## Sections

The authoritative list, with types, bounds and descriptions, is the JSON Schema `backend/scrollback.schema.json`
(regenerate with `uv run python -m app.config schema > scrollback.schema.json`). The example file references it on its
first line (`# yaml-language-server: $schema=./scrollback.schema.json`), so VS Code (YAML extension), Zed, JetBrains and
Neovim autocomplete keys and flag mistakes as you type.

| Section | What |
|---|---|
| `ai` | `provider`, `models` per task (`default`, `pipeline`, `ask`, `fast`), `timeout_s`, `api_base`, `bins` — see [providers.md](providers.md) |
| `pipeline.long_video_s` | Videos longer than this keep only frames and a thumbnail |
| `pipeline.steps.<name>` | `enabled` plus the step's own options (below) |
| `pipeline.per_source.<kind>.skip` | Steps to skip for one kind of save (`instagram`, `youtube`, `x`, `reddit`, `hn`, `web`, `image`, `video`, `note`, plugin kinds) |
| `recall` | `daily_limit`, `desired_retention` (FSRS), `reminder_hour` |
| `digest` | `enabled`, `weekday` (the day each digest week starts) |
| `search` | `max_distance`, `related_max_distance`, `connect_max_distance`, `rerank_min_score`, `rerank_relative_gap`, `rerank_keyword_floor` |
| `members` | `invite_expiry_hours` (72), `device_link_minutes` (15), `max_failed_logins` (10 per address per 10 minutes, for sign-in and invite links) — see [design/vaults.md](design/vaults.md) |
| `sources.<kind>.enabled` | Accept new saves of this kind (a refused share gets a clear message) |
| `prompts.dir` | Folder with your own prompt templates (below) |

### Pipeline steps

Every save goes through these steps, in this order:

| Step | Does | Options |
|---|---|---|
| `fetch` | Downloads the post / video / page / upload. Always on. | — |
| `media` | Thumbnail, audio track, small 480p copy of videos | — |
| `visual` | Shot detection, keyframes, on-screen text | `max_keyframes` (10), `ocr_languages` ([en, hi]), `device` (auto) |
| `transcribe` | Speech to text with Whisper | `engine` (auto), `model` (large-v3-turbo), `language` (null = detect), `device`, `compute_type`, `beam_size`, `separate_vocals`, `api_*` — [below](#speech-to-text-engines) |
| `craft` | Videos: how it was made | — |
| `understand` | The AI writes title, summary, key points, Recall questions, topics, tags | `max_key_points` (8), `max_key_points_long` (12), `long_chars` (4000), `max_topics` (2) |
| `verify` | A cheaper model fact-checks the notes | `mode`: `off` \| `check` \| `check+rewrite` (default); `rewrite_below_score` (55), `rewrite_unsupported_fraction` (0.3), `rewrite_timeout_s` (150) |
| `index` | Embeddings for search, Ask and related saves | — |

```yaml
pipeline:
  steps:
    craft: {enabled: false}          # skip "how it was made" for everything
    verify: {mode: check}            # check notes, never pay for a re-write
    visual: {max_keyframes: 6}
  per_source:
    web: {skip: [craft]}
    reddit: {skip: [visual]}
```

### Speech-to-text engines

The `transcribe` step separates the voice from music (Demucs), finds the stretches of speech (Silero VAD), runs
Whisper on those stretches only, and drops Whisper's usual hallucinations. Which Whisper does the work is
`pipeline.steps.transcribe.engine`:

| `engine` | Runs on | Notes |
|---|---|---|
| `auto` (default) | — | `mlx-whisper` on an Apple Silicon Mac, `faster-whisper` everywhere else |
| `mlx-whisper` | Apple Silicon (Mac GPU) | The native Mac setup's engine |
| `faster-whisper` | CPU (int8) or NVIDIA GPU (float16), any OS | [CTranslate2](https://github.com/SYSTRAN/faster-whisper); the Docker images use it |
| `api` | A transcription service | Through LiteLLM: OpenAI (`openai/whisper-1`), Groq (`groq/whisper-large-v3-turbo`), Azure, Deepgram, or any OpenAI-compatible server (`api_base`) |
| a plugin | — | [extending.md](extending.md#transcription-engine-plugins), e.g. whisper.cpp |

All engines give the same result shape: timestamped segments, the detected language, and the text kept in its own
language (`transcript_en` is filled only for English; the `understand` step writes the English version of anything
else).

| Option | Default | |
|---|---|---|
| `model` | `large-v3-turbo` | A Whisper size (`tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo`) or a model repo for the engine. Sizes map to each engine's own repo (`mlx-community/whisper-large-v3-turbo` for MLX), and MLX repo names written for a Mac still work on faster-whisper. |
| `language` | `null` | Force the spoken language (`en`, `hi`, …); `null` detects it per save |
| `device` | `auto` | Where Demucs and faster-whisper run: `auto` (NVIDIA GPU, else Apple GPU, else CPU), `cpu`, `cuda`, `mps`. MLX always uses the Apple GPU; faster-whisper treats `mps` as `cpu`. |
| `compute_type` | `auto` | faster-whisper precision: `auto` = `float16` on a GPU, `int8` on the CPU; or `int8_float16`, `float32`, … |
| `beam_size` | `5` | faster-whisper beam search; `1` (greedy) is faster on a CPU |
| `separate_vocals` | `true` | `false` skips Demucs: much faster on a CPU, but music under speech then reaches Whisper |
| `api_model`, `api_base`, `api_timeout_s` | `openai/whisper-1`, `null`, `300` | `engine: api` only. The key comes from the environment (`OPENAI_API_KEY`, `GROQ_API_KEY`, …). Only speech is sent (the rest is silenced), in 10-minute pieces. |

`pipeline.steps.visual.device` does the same for shot detection (TransNetV2) and EasyOCR. Asking for a GPU that
isn't there falls back to the CPU with a warning. A save that fails because the engine can't run here (e.g.
`mlx-whisper` in Docker) says so in its error detail.

```yaml
pipeline:
  steps:
    transcribe: {engine: faster-whisper, model: small, beam_size: 1}   # a small CPU-only server
    # transcribe: {engine: api, api_model: groq/whisper-large-v3-turbo} # GROQ_API_KEY in .env
```

A step whose prerequisite is off is skipped too (`verify` needs `understand`). Each saved item's API record lists the
steps it goes through (`steps`), and `current_step` keeps the same stable names. Plugins add steps with their own
options under `pipeline.steps.<their name>` — see [extending.md](extending.md#step-plugins).

### Validation

Unknown keys are rejected (a typo never passes silently), and values are checked against their bounds. A bad file at
start-up stops the API and worker with a message naming the key, e.g.

```
/…/backend/scrollback.yaml is invalid:
  pipeline.steps.visual.max_keyframs: unknown key
  recall.daily_limit: Input should be greater than or equal to 1
```

## Changes apply without a restart

Workers re-read the file (when its modification time changes) before each job, and the API on each request — a new
AI provider or model, step switches, thresholds and prompt overrides take effect on the next save or call. If you
break the file while the app runs, the last good configuration stays in use, the error is logged, and Settings ›
Pipeline shows it until you fix the file.

Pipeline changes affect **new saves**. To apply them to older ones use Settings › Advanced › *Re-run understanding*
(from `understand`) or *Re-run everything* (from `media`).

## In the app

**Settings › Pipeline & AI** (`/settings/pipeline`) shows the steps in order with on/off switches and their options,
per-kind skips and accepted kinds, the AI provider and models (with the provider's health), Recall / digest / search,
and the prompt templates (with a *Customized* badge for overridden ones). Saving writes `scrollback.yaml`: comments
and layout are kept (ruamel.yaml round-trip), the previous version is kept as `scrollback.yaml.bak`, and the write is
atomic. Values that come from `.env` or the environment are read-only there. Two people editing at once get a
"changed meanwhile" error instead of overwriting each other.

API: `GET /api/config` → `{config, origins, schema, steps, source_kinds, providers, prompts, path, version, error}`;
`PUT /api/config` with `{"patch": {"recall": {"daily_limit": 8}}, "version": "<from GET>"}` (a `null` value removes
the key, i.e. back to the default) → the same payload, or 422 `{"message", "errors": ["path: problem", …]}`.

## Prompts

Every prompt Scrollback sends is a Jinja2 template in `backend/app/prompts/`. To change one:

```yaml
prompts:
  dir: prompts        # relative to scrollback.yaml → backend/prompts/
```

```bash
mkdir -p backend/prompts
cp backend/app/prompts/understand_instructions.j2 backend/prompts/   # then edit the copy
```

A file in `prompts.dir` with the same name as a built-in one replaces it; `{% include %}` looks there first too, so you
can override just `understand_instructions.j2` and keep `understand.j2`. Overrides are re-read when they change.
Templates render with `StrictUndefined` (a misspelt variable is an error, not blank text), `trim_blocks` and
`lstrip_blocks`; trailing newlines are dropped; `pyrepr` is available as a filter. Changing a prompt changes future
calls only — reprocess to rewrite existing notes.

| Template | Used by | What | Variables |
|---|---|---|---|
| `understand_system.j2` | understand | System prompt (no variables). | — |
| `understand_instructions.j2` | understand | What to write for a save (title, summary, key points, topics, tags, …). Included by understand.j2. | `max_key_points` |
| `understand.j2` | understand | The user prompt: instructions + everything known about the save. | `max_key_points`, `owner`, `kind`, `kind_label`, `is_video`, `source_title`, `existing_topics`, `corrections`, `collections`, `existing_tags`, `frame_names`, `caption`, `body_text`, `screen_text`, `segments`, `transcript`, `transcript_en`, `craft`, `note`, `feedback`, `vault_contexts` (optional) |
| `verify_system.j2` | verify | System prompt (no variables). | — |
| `verify_instructions.j2` | verify | How to fact-check notes. Included by verify.j2. | — |
| `verify.j2` | verify | The user prompt for the fact check. | `sources`, `notes` |
| `craft_system.j2` | craft | System prompt (no variables). | — |
| `craft.j2` | craft | How a video was made. | `caption`, `transcript`, `signals`, `sheets`, `vocabulary` |
| `ask_plan_system.j2` | Ask | System prompt (no variables). | — |
| `ask_plan.j2` | Ask | Turn a question into search queries. | `question`, `history`, `conversation` |
| `ask_answer_system.j2` | Ask | System prompt. | `vault_name`, `vault_context` (optional: only when asking in a vault with a context) |
| `ask_answer.j2` | Ask | Answer from numbered sources. | `question`, `sources`, `history`, `conversation`, `owner` |
| `connect_system.j2` | connections | System prompt (no variables). | — |
| `connect.j2` | connections | How a new save relates to earlier ones. | `item`, `neighbours` |
| `synthesis_system.j2` | topic summaries, weekly digest | System prompt. | `vault_name`, `vault_context` (optional: only for a shared vault with a context) |
| `synthesis.j2` | topic summaries, weekly digest | 'What you know' about a topic / a week. | `topic`, `sources` |
| `tidy_system.j2` | topic tidy-up | System prompt (no variables). | — |
| `tidy.j2` | topic tidy-up | Suggest topic merges. | `topics` |
| `creator_system.j2` | creator analysis | System prompt (no variables). | — |
| `creator.j2` | creator analysis | What works for a creator. | `handle`, `items` |
| `profile_system.j2` | your profile | System prompt (no variables). | — |
| `profile_write.j2` | your profile | Learn the owner's profile. | `evidence` |
| `profile_condense.j2` | your profile | Condense an edited profile. | `profile` |
| `translate_query_system.j2` | search | System prompt (no variables). | — |
| `translate_query.j2` | search | Hinglish search query to English. | `query` |
| `repair_json.j2` | every structured call | Retry after a reply that wasn't valid JSON. | `prompt`, `reply`, `problem` |

Variables of `understand.j2` in detail: `existing_topics` is a list of `{name, count, description}`, `collections` a
list of `{name, description, examples}` (titles), `existing_tags` a list of `(tag, count)`, `segments` a list of
`{start, text}` (seconds), `owner` the learned profile text ("" when there's none yet), `feedback` the checker's
critique when re-writing. The full list with descriptions is `TEMPLATES` in `backend/app/prompts/__init__.py`.
Provider plumbing (JSON-schema instructions for CLIs without native schemas, image notes) stays in `app/ai/`.
