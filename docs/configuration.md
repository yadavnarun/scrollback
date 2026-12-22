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

`ALLOW_PRIVATE_URLS` is one of these too: saved links to private or local addresses (`127.0.0.1`, `192.168.x.x`,
other containers) are refused unless it's `true`, so nobody who can save a link can make the server fetch your
internal network.

Values in `.env` or the environment are read when the app starts, so they need a restart: `deploy/scrollback restart`
on a Mac, `docker compose up -d` in Docker (`docker compose restart` keeps the old values). The YAML is re-read
without one ([below](#changes-apply-without-a-restart)).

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
| `pipeline.overlap` | `true`: run independent work side by side within a save (frames + OCR while it's transcribed, the edit analysis while its notes are written). `false` = one step at a time (less memory, easier to debug) |
| `pipeline.steps.<name>` | `enabled` plus the step's own options (below) |
| `pipeline.per_source.<kind>.skip` | Steps to skip for one kind of save (`instagram`, `youtube`, `tiktok`, `x`, `reddit`, `hn`, `bluesky`, `web`, `document`, `audio`, `image`, `video`, `note`, plugin kinds) |
| `recall` | `daily_limit`, `desired_retention` (FSRS), `reminder_hour` |
| `digest` | `enabled`, `weekday` (the day each digest week starts) |
| `search` | `max_distance`, `related_max_distance`, `connect_max_distance`, `rerank_min_score`, `rerank_relative_gap`, `rerank_keyword_floor` |
| `research` | Deeper: `mode` (`auto` \| `manual` \| `off`; auto), `max_nodes` (5), `sources_per_node` (3), `daily_limit` (40), `refresh_days` (90), `writer` (`fast` \| `pipeline`; fast — the model that writes each note), `concurrency` (3 things researched at once), `engine` (`ddgs`, `searxng` or a searcher plugin; ddgs), `searxng_url` (null) — see [research.md](research.md) |
| `export` | `obsidian_dir` (null = off): a folder kept in sync as Obsidian notes — see [graph.md](graph.md#obsidian) |
| `members` | `invite_expiry_hours` (72), `device_link_minutes` (15), `max_failed_logins` (10 per address per 10 minutes, for sign-in and invite links) — see [design/vaults.md](design/vaults.md) |
| `sources.<kind>.enabled` | Accept new saves of this kind (a refused share gets a clear message) |
| `prompts.dir` | Folder with your own prompt templates (below) |

### Pipeline steps

Every save goes through these steps, in this order. The notes (`understand`) are shown as soon as they're written;
`verify`, `craft` and `index` then refine the save in place before it's marked ready. `visual` runs alongside
`transcribe`, and `craft` starts alongside `understand` (`pipeline.overlap`).

| Step | Does | Options |
|---|---|---|
| `fetch` | Downloads the post / video / page / document / upload. Always on. | `render_js` (`off` \| `auto`), `render_timeout_s` (30), `comments` (40: how many top comments to read with a YouTube video, Instagram reel or Bluesky post; `0` = none), `max_document_mb` (50), `max_audio_mb` (300), `gitea_hosts` ([codeberg.org, gitea.com]), `gitlab_hosts` ([gitlab.com]), `youtube_auto_captions_over_s` (900: longer YouTube videos without creator subtitles use YouTube's automatic captions instead of Whisper; 0 = never) — [below](#links-documents-and-javascript-pages) |
| `media` | Thumbnail, audio track, small 480p copy of videos | — |
| `transcribe` | Speech to text with Whisper | `engine` (auto), `model` (large-v3-turbo), `language` (null = detect), `device`, `compute_type`, `beam_size`, `separate_vocals` (auto), `temperature_fallback` (1), `api_*` — [below](#speech-to-text-engines) |
| `visual` | Shot detection, keyframes, on-screen text (alongside `transcribe`) | `max_keyframes` (10), `ocr_languages` ([en, hi]), `device` (auto) |
| `understand` | The AI writes title, summary, key points, Recall questions, topics, tags | `max_key_points` (8), `max_key_points_long` (12), `long_chars` (4000), `max_topics` (2), `direct_chars` (60000), `max_chunks` (8), `chunk_chars` (40000) — [long documents](#long-documents) |
| `verify` | A cheaper model fact-checks the notes | `mode`: `off` \| `check` \| `check+rewrite` (default); `rewrite_below_score` (55), `rewrite_unsupported_fraction` (0.3), `rewrite_timeout_s` (150) |
| `craft` | Videos: how it was made (starts alongside `understand`; reused on reprocess when the video and words are unchanged) | — |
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

### Links, documents and JavaScript pages

A shared link is routed by what the server actually sends back (its bytes first, then its `Content-Type`, then the
file name), not by how the URL looks:

| The link serves | Becomes | Read with |
|---|---|---|
| An HTML page | `web` item | trafilatura (title, author, date, lead image, article text) |
| PDF, DOCX, PPTX, XLSX, EPUB, ODT/ODP/ODS, RTF, TXT, Markdown, CSV, JSON | `document` item, original kept (Open / Download on the item page) | pdfminer.six + pypdf (PDF, page by page with `[Page N]` markers; first page rendered with pypdfium2 as the thumbnail; scanned PDFs become page images for OCR), markitdown (DOCX, PPTX, XLSX, EPUB, CSV), striprtf, built-in OpenDocument reader |
| An image | `web` item with that image | the visual step (OCR) |
| An audio file (MP3, M4A, WAV, OGG/Opus, FLAC, AAC) | `audio` item | the media + transcribe steps (Whisper), like a video without pictures |
| A video file | `video` item | the media, visual and transcribe steps |

Uploads (`POST /api/reels/upload`, the app's *Choose a file* and the Android share sheet) accept the same documents
(up to `max_document_mb`) and audio files (up to 95 MB), checked by their bytes. Old binary Office files (.doc, .xls,
.ppt) and password-protected PDFs are refused with a message saying what to do instead.

Some hosts are read through their public APIs instead of their pages (`backend/app/pipeline/hosts.py`): GitHub,
GitLab (`gitlab_hosts`) and Gitea/Forgejo servers such as Codeberg (`gitea_hosts`) for repositories (description,
topics, stars, README), single files, issues and pull/merge requests; arXiv (title, authors, abstract and categories
from the export API, full text from the PDF); Wikipedia (summary and the full plain-text article); and public Google
Docs, Slides and Sheets (their text/CSV exports; a file that isn't shared as "Anyone with the link" gets a message
saying how to share it). GitHub allows 60 API calls an hour without a token; set `GITHUB_TOKEN` in `backend/.env`
for 5,000. Different links to the same arXiv paper (abstract, PDF, HTML) or Google Doc (edit, view) are one save.

**JavaScript pages.** When a page gives almost no text, Scrollback works out why: a login form or paywall gets a
message saying so; a page that builds its text with JavaScript is rendered in headless Chromium if `render_js: auto`
and Playwright is installed, and otherwise fails with a message explaining `render_js`. Playwright is an optional
extra, not a requirement:

```sh
cd backend && uv sync --extra render && uv run playwright install chromium   # ~150 MB browser download
```

```yaml
pipeline:
  steps:
    fetch:
      render_js: auto          # quote "off" if you write it: unquoted YAML off/on are booleans (also accepted)
      max_document_mb: 100
      gitea_hosts: [codeberg.org, gitea.com, git.example.org]
```

### Long documents

Text up to `direct_chars` (60,000 characters, about 25 pages) goes to the AI in one piece, as before. A longer
document is cut along its page, slide or section boundaries into at most `max_chunks` parts of about `chunk_chars`
characters; each part gets one AI call (prompt `understand_part.j2`) for a short summary and its key facts with their
page/slide/section, and the notes are then written from the document's opening plus those part notes, citing pages
where they can ("(p. 12)"). So a 300-page PDF costs at most `max_chunks` + 1 calls (when a document is longer than
`max_chunks × chunk_chars`, each part's beginning is read). The part notes are kept with the item (shown as its
*Outline*) and reused when only the fact check's re-write runs again. Search and Ask index **all** of the text,
not just what the AI read.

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
| `device` | `auto` | Where Demucs (when on) and faster-whisper run: `auto` (NVIDIA GPU, else Apple GPU, else CPU), `cpu`, `cuda`, `mps`. MLX always uses the Apple GPU; faster-whisper treats `mps` as `cpu`. |
| `compute_type` | `auto` | faster-whisper precision: `auto` = `float16` on a GPU, `int8` on the CPU; or `int8_float16`, `float32`, … |
| `beam_size` | `5` | faster-whisper beam search; `1` (greedy) is faster on a CPU |
| `separate_vocals` | `auto` | Demucs vocal separation, run only once speech has been found in the original mix (no speech = nothing is transcribed). `auto` = only on an NVIDIA GPU, where it costs a second or two; on a CPU or an Apple GPU it made Whisper about 3x slower *and* less accurate on real saves (its artefacts set off Whisper's temperature retries), so it's off there. `on` / `off` (or `true` / `false`) force it. |
| `temperature_fallback` | `1` | When Whisper decodes a stretch badly it retries at a higher temperature (+0.2 each): at most this many retries (0–5; Whisper's own default is 5, which mostly re-decodes the same audio and adds made-up text) |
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

### Search models

Search, Ask, related items and connections use two local models (fastembed, ONNX, CPU), set in `backend/.env` /
the environment only:

| Variable | Default | Size | Does |
|---|---|---|---|
| `EMBED_MODEL` | `intfloat/multilingual-e5-large-int8` | 0.56 GB | turns saves and queries into vectors (search by meaning) |
| `RERANK_MODEL` | `BAAI/bge-reranker-v2-m3-int8` | 0.57 GB | drops meaning-only matches that aren't really about the query |

Both are int8 exports of the full-precision models earlier versions used (`intfloat/multilingual-e5-large`, 2.24 GB,
and `BAAI/bge-reranker-v2-m3`, 2.27 GB). On a labelled eval (`backend/scripts/eval_retrieval.py`: the sample library
plus near-duplicate distractors, some of it Hindi, 69 queries) they find the same items: recall@5 94.6 vs 94.1, MRR
97.1 vs 97.1, every no-answer query still empty, and a search's reranking is about a quarter faster.

**An install keeps the embedding model it started with.** The first start records it in the database (`app_meta`): an
install that already had items before the int8 defaults (0.4 and earlier) keeps the full-precision one, so its vectors
stay valid; a new install records the default above. A later release changing the default doesn't change yours. The
reranker isn't tied to anything stored, so it is always the default above unless you set `RERANK_MODEL` (an older
install downloads it, 0.57 GB, on its first start after upgrading).

**To switch**, set `EMBED_MODEL` / `RERANK_MODEL` and restart. A new reranker just takes over. A new embedding model
makes the stored vectors meaningless, so on start the app drops them (resizing the column if the new model's vectors
have another size) and the worker re-embeds the whole library in the background; search by words keeps working
meanwhile, search by meaning fills back in as it goes. Any model fastembed lists works, plus the multilingual e5
family: `intfloat/multilingual-e5-{small,base}` and their `-int8` versions. The distance thresholds under `search`
are calibrated for e5; other families (e.g. `BAAI/bge-m3`) need their own `search.max_distance`. Once switched, the old
model's folder under the model cache (`data/models`, or the `models` volume in Docker) can be deleted.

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
| `understand.j2` | understand | The user prompt: instructions + everything known about the save. | `max_key_points`, `owner`, `kind`, `kind_label`, `is_video`, `source_title`, `existing_topics`, `corrections`, `collections`, `existing_tags`, `frame_names`, `caption`, `body_text`, `screen_text`, `segments`, `transcript`, `transcript_en`, `craft`, `note`, `feedback`, `vault_contexts` (optional), `long_document` (optional) |
| `understand_part_system.j2` | understand (long documents) | System prompt (no variables). | — |
| `understand_part.j2` | understand (long documents) | Notes on one part of a long document (summarised part by part before the final write-up). | `index`, `total`, `where`, `title`, `kind_label`, `max_points`, `text` |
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
| `research_plan_system.j2` | Deeper | System prompt (no variables). | — |
| `research_plan.j2` | Deeper | Pick what a save mentions that is worth looking up. | `item`, `max_nodes`, `parent` (`{name, kind}` when expanding a node, else none) |
| `research_node_system.j2` | Deeper | System prompt (no variables). | — |
| `research_node.j2` | Deeper | A cited note about one thing, from web sources. | `seed` (`{name, kind, mention}`), `sources` |
| `themes_system.j2` | themes | System prompt (no variables). | — |
| `themes.j2` | themes | Name the clusters found in the library. | `clusters` |
| `tag_merge_system.j2` | tag tidy-up | System prompt (no variables). | — |
| `tag_merge.j2` | tag tidy-up | Confirm which near-duplicate tags are the same idea. | `groups` |
| `translate_query_system.j2` | search | System prompt (no variables). | — |
| `translate_query.j2` | search | Hinglish search query to English. | `query` |
| `repair_json.j2` | every structured call | Retry after a reply that wasn't valid JSON. | `prompt`, `reply`, `problem` |

Variables of `understand.j2` in detail: `existing_topics` is a list of `{name, count, description}`, `collections` a
list of `{name, description, examples}` (titles), `existing_tags` a list of `(tag, count)`, `segments` a list of
`{start, text}` (seconds), `owner` the learned profile text ("" when there's none yet), `feedback` the checker's
critique when re-writing. The full list with descriptions is `TEMPLATES` in `backend/app/prompts/__init__.py`.
Provider plumbing (JSON-schema instructions for CLIs without native schemas, image notes) stays in `app/ai/`.
