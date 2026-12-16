<p align="center">
  <img src="docs/brand/mark.svg" width="72" alt="Scrollback logo">
</p>

<h1 align="center">Scrollback</h1>

<p align="center">
  <b>Everything you saved from the feed, actually remembered.</b><br>
  You save 50 reels a week and remember none of them. Scrollback watches what you save, keeps the ideas worth keeping,<br>
  and hands them back when they matter: as answers, connections and a one-minute daily recall.
</p>

<p align="center">
  <a href="https://github.com/yadavnarun/scrollback/actions/workflows/ci.yml"><img src="https://github.com/yadavnarun/scrollback/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/license-MIT-f04d2d" alt="MIT licence">
  <img src="https://img.shields.io/badge/self--hosted-Mac%20%C2%B7%20Linux%20%C2%B7%20Docker-1d1512" alt="Self-hosted on a Mac, Linux or Docker">
  <img src="https://img.shields.io/badge/AI-Claude%20%C2%B7%20ChatGPT%20%C2%B7%20Gemini%20%C2%B7%20Copilot%20%C2%B7%20API%20keys%20%C2%B7%20Ollama-f6df6e" alt="Bring your own AI">
</p>

![Scrollback on a phone: Today, a save with its key points, Ask, Recall and Search](docs/screenshots/hero.png)

Share anything from your phone or browser (an **Instagram reel, YouTube video, X post, Reddit thread, Hacker News post,
web page, PDF or other document (Word, PowerPoint, Excel, EPUB, OpenDocument, text), podcast or other audio file, GitHub /
GitLab / Codeberg repo, arXiv paper, Wikipedia article, public Google Doc, screenshot or screen recording**) and a pipeline on your own machine watches it, listens to it, reads it and
files it. Then Scrollback helps you *use* what you saved instead of hoarding it.

<p align="center">
  <img src="docs/screenshots/demo.gif" width="320" alt="A 20-second tour on a phone: Today, a saved reel's key points and how it was made, a Recall card, and an Ask answer citing two saves">
</p>

<sub>All screenshots use a fictional demo library (`backend/scripts/seed_demo.py`): made-up creators, generated artwork.</sub>

> [!IMPORTANT]
> **What you'll need**
> - **A machine that stays on:** an Apple Silicon Mac (native setup, fastest), or any Linux / Windows (WSL 2) / Mac
>   box with Docker. Plan for 16 GB of RAM for the native Mac setup (8 GB with one worker) or 8 GB free for Docker
>   (in Docker Desktop, raise its memory limit to 10 GB+), and about 25 GB of disk (the ~6 GB image or the Mac's
>   dependencies, ~6 GB of models, your library).
> - **An AI:** in Docker, an API key (OpenAI, Anthropic, Gemini…) or a local Ollama. On a Mac you can also use your
>   Claude, ChatGPT or Google plan through its CLI. See [Bring your own AI](#bring-your-own-ai) for how many calls a
>   save makes.
> - **For Instagram reels:** a `cookies.txt` from a *spare* Instagram account, since Instagram usually blocks
>   anonymous downloads ([how](#instagram-downloads-cookies)). YouTube, web pages, documents and most other sources
>   need nothing extra.
> - **To share from your phone:** an HTTPS address for your server, e.g. a domain on Cloudflare
>   ([how](#get-it-on-your-phone-cloudflare-tunnel)). Without it you can still use the browser extension and the web app.

## What it does

| | |
|---|---|
| **Understands every save** | A summary, up to 8 grounded key points (12 for long saves) with timestamps, topics, tags and the people and tools mentioned, in English, Hindi or Hinglish. |
| **Explains how a video was made** | Shot cuts, camera motion and audio beats feed a craft pass that names the techniques (speed ramps, J-cuts, whip pans…) and how to recreate each one. |
| **Goes deeper than the save** | Every save is a seed: the papers, people, tools, ideas and claims it mentions are looked up on the web (OpenAlex, Wikipedia, web search) and written up as cited notes that check what the save said ("checks out", "more to it", "sources disagree"). Notes are shared between saves and can be expanded again and again. [More](docs/research.md) |
| **Checks its own work** | A second model verifies each key point against the source and drops what it can't support. |
| **Makes it stick** | A one-minute daily Recall with swipeable cards scheduled by [FSRS](https://github.com/open-spaced-repetition/py-fsrs), a weekly digest, and "try this week" tactics. |
| **Answers from your library only** | Ask in plain language; every claim cites the save it came from, or the research note about something a save mentions. Answers follow the graph: explained connections and Deeper notes around the best matches are read too. |
| **Connects the dots** | Explained, typed connections between saves (same idea, builds on, an example of, disagrees), themes found by clustering the whole library graph, near-duplicate tags merged, and a cited "what you know" summary per topic. [More](docs/graph.md) |
| **A graph you can see — in the app or in Obsidian** | An interactive graph of saves, research and shared names, coloured by theme, with a small neighbourhood graph on every item. Or keep a folder of `[[linked]]` notes in your Obsidian vault in sync. [More](docs/graph.md) |
| **Learns you** | Stars, skips and searches build a profile that steers future summaries and files new saves into your collections. |
| **Finds anything** | Hybrid search (Postgres full-text + multilingual embeddings, reranked) over what was said, shown on screen or noted. |
| **Shared vaults** | Invite family or teammates to your server. Everyone keeps a private library, groups share vaults with a context that steers Ask, topic summaries and digests, and a save can go to several vaults at once (processed once). Recall, notes and profiles stay personal. |
| **Reads documents too** | PDFs (page by page, with a first-page preview; scanned PDFs are OCR'd), Word, PowerPoint, Excel, EPUB, OpenDocument, RTF, Markdown, CSV and JSON, from a link or an upload, with the original kept to open or download. Long documents are summarised part by part, with key points citing pages, and every page is searchable. Podcasts and other audio files are transcribed. |
| **Knows the big sites** | GitHub, GitLab and Codeberg/Gitea repos (README, topics, stars), issues and files; arXiv papers (abstract plus full text); Wikipedia articles; public Google Docs, Slides and Sheets, all through their public APIs. Pages that need JavaScript can optionally be rendered with Playwright. |
| **Saves from anywhere** | Android share sheet (installable PWA), an iOS Shortcut, and a browser extension for Chrome, Edge and Firefox. Offline shares wait on the phone and sync later. |

<table>
<tr>
<td><img src="docs/screenshots/today.png" width="200" alt="Today"></td>
<td><img src="docs/screenshots/item.png" width="200" alt="A save with key points"></td>
<td><img src="docs/screenshots/craft.png" width="200" alt="How it's made"></td>
<td><img src="docs/screenshots/ask.png" width="200" alt="Ask, with citations"></td>
</tr>
<tr>
<td><img src="docs/screenshots/recall.png" width="200" alt="Recall"></td>
<td><img src="docs/screenshots/search.png" width="200" alt="Search"></td>
<td><img src="docs/screenshots/browse.png" width="200" alt="Browse"></td>
<td><img src="docs/screenshots/today-dark.png" width="200" alt="Dark mode"></td>
</tr>
</table>

<p align="center"><img src="docs/screenshots/desktop-item.png" width="820" alt="A save on desktop"></p>

<p align="center"><img src="docs/screenshots/extension.png" width="320" alt="The browser extension"></p>

## Bring your own AI

Scrollback doesn't ship a model; it uses the one you already pay for. Pick it with `AI_PROVIDER` (`backend/.env` on a
Mac, `.env` in Docker):

| Provider | How it authenticates | Works in | Notes |
|---|---|---|---|
| `claude-cli` (Mac default) | Your Claude plan, via the official [Claude Code](https://claude.com/claude-code) CLI | Mac setup only | Structured output, images, streaming |
| `codex-cli` | Your ChatGPT plan, via the [Codex](https://developers.openai.com/codex) CLI | Mac setup only | Structured output, images |
| `antigravity-cli` | Your Google AI plan, via the Antigravity CLI | Mac setup only | Structured output |
| `gemini-cli` · `copilot-cli` | Gemini API key / GitHub Copilot plan | Mac setup only | JSON validated after the fact |
| `api` (Docker default) | Any API key through [LiteLLM](https://github.com/BerriAI/litellm): OpenAI, Anthropic, Gemini, Azure, GitHub Models, Ollama… | Docker and Mac | Model per task with `AI_MODEL_PIPELINE` / `_ASK` / `_FAST` |

The provider CLIs aren't in the Docker image, so **in Docker you need an API key or Ollama**; a Claude, ChatGPT or
Google plan works only with the native Mac setup.

**How many calls?** A typical save makes about 4–5 calls (notes, a check, related saves, and for videos how it was
made), and automatic [Deeper research](docs/research.md) adds up to 6 more, so **budget about 10 calls per save**. On
a plan with usage limits, set `research.mode: manual` (Settings › Pipeline › Deeper) to research only when you tap
**Go deeper**, which brings it back to about 5.

Providers and content sources are plugins (Python entry points), so you can add your own; see
[docs/providers.md](docs/providers.md) and [docs/extending.md](docs/extending.md).

## How it works

```mermaid
flowchart LR
  share["Share sheet · iOS Shortcut ·<br/>browser extension"] --> api["FastAPI"]
  api --> q[("Procrastinate queue<br/>(in Postgres)")]
  q --> w["Workers"]
  subgraph pipeline["Pipeline (per save)"]
    direction LR
    f[fetch] --> m[media] --> v[visual] --> t[transcribe] --> c[craft] --> u[understand] --> vf[verify] --> i[index]
  end
  w --> pipeline
  i --> db[("Postgres + pgvector")]
  db --> app["PWA: Today · Search · Ask · Recall · Browse"]
```

| Step | What happens |
|---|---|
| **fetch** | yt-dlp for Instagram/YouTube, fxtwitter for X, the Reddit and HN APIs, trafilatura for pages (optionally rendered with Playwright), public APIs for GitHub/GitLab/Gitea, arXiv, Wikipedia and Google Docs, markitdown / pdfminer.six / pypdf for documents, or the uploaded file (type checked from its bytes). Links are routed by what the server really sends: a page, a document, an image or an audio file |
| **media** | ffmpeg normalises the video; long videos keep only frames |
| **visual** | TransNetV2 shot detection (Apple or NVIDIA GPU, or CPU), perceptual-hash de-duplication, OCR where on-screen text changes (RapidOCR; EasyOCR for Devanagari) |
| **transcribe** | Demucs separates voice from music, Silero VAD finds speech, Whisper large-v3-turbo transcribes (MLX on a Mac, faster-whisper on Linux / Docker / NVIDIA, or a service); Hindi is kept and translated |
| **craft** | OpenCV optical flow, cut rate and librosa onsets, plus contact sheets read by the model, become named techniques with evidence |
| **understand** | The model writes the summary, key points, Recall questions, topics and tags as schema-validated JSON, steered by your learned profile. Long documents are first summarised in a bounded number of parts |
| **verify** | A fast model checks each point against the source; unsupported points and wrong tags are removed, and only misleading notes are rewritten |
| **index** | Chunks embedded with multilingual-e5 into pgvector, alongside Postgres full-text |
| **deeper** | After a save is ready, a background job researches what it mentions: OpenAlex for papers, [ddgs](https://github.com/deedy5/ddgs) or SearXNG for web search, Wikipedia as the fallback, then a cited note per thing ([docs/research.md](docs/research.md)) |
| **themes** | After every few new saves: near-duplicate tags merged (embeddings propose, the model confirms), then Louvain clustering over a weighted graph of meaning, explained links, shared research and shared names; the model names each theme ([docs/graph.md](docs/graph.md)) |

### Built from battle-tested parts

| Concern | Tool |
|---|---|
| Web app | React · Vite PWA · Tailwind v4 · [shadcn/ui](https://ui.shadcn.com) (Radix) · TanStack Query · Motion · Embla · react-markdown |
| Offline & updates | Workbox background sync · vite-plugin-pwa |
| Browser extension | [WXT](https://wxt.dev) (Chrome, Edge, Firefox from one codebase) |
| API & data | FastAPI · SQLAlchemy 2 · Alembic · Postgres 17 + pgvector |
| Jobs | [Procrastinate](https://procrastinate.readthedocs.io) (Postgres-native queue, locks, retries, periodic tasks, stalled-job recovery) |
| Spaced repetition | [FSRS](https://github.com/open-spaced-repetition/py-fsrs) |
| Research | [OpenAlex](https://openalex.org) · [ddgs](https://github.com/deedy5/ddgs) / [SearXNG](https://github.com/searxng/searxng) · Wikipedia API |
| AI | Official CLIs · LiteLLM · Instructor · jsonschema |
| Documents | [markitdown](https://github.com/microsoft/markitdown) (DOCX, PPTX, XLSX, EPUB) · pdfminer.six · pypdf · pypdfium2 · striprtf · trafilatura · optional Playwright |
| Media & ML | yt-dlp · ffmpeg · TransNetV2 · OpenCV · librosa · RapidOCR/EasyOCR · Demucs · Silero VAD · MLX Whisper · faster-whisper · fastembed |
| Quality | [Inspect AI](https://inspect.aisi.org.uk) evals (`backend/evals/`) · pytest (500+ tests against real Postgres) · Vitest · axe-core |

## Try it with demo data

You need Docker, [uv](https://docs.astral.sh/uv/) and Node 20+. The first run installs the backend (several GB) and
the seed script downloads the ~2 GB search model to embed the demo saves (the ~2 GB reranker follows on the first
search). On Linux, run `(cd backend && uv sync --extra cpu)` first to get the CPU-only PyTorch build.

```bash
docker compose -f docker-compose.dev.yml up -d db                 # Postgres + pgvector on :5433
docker compose -f docker-compose.dev.yml exec db createdb -U reel reel_demo
(cd frontend && npm ci && npm run build)
cd backend
export DATABASE_URL=postgresql+psycopg://reel:reel@localhost:5433/reel_demo DATA_DIR=../data-demo
uv run alembic upgrade head && uv run python scripts/seed_demo.py
APP_TOKEN=demo SESSION_SECRET=demo COOKIE_SECURE=false uv run uvicorn app.main:app --port 47699
```

Open http://localhost:47699 and sign in with `demo`. `APP_TOKEN=demo` and `SESSION_SECRET=demo` are for this local
demo only; a real install needs long random values for both.

## Self-host with Docker

Linux (CPU or NVIDIA GPU), Windows with WSL 2, or any Mac:

```bash
git clone https://github.com/yadavnarun/scrollback && cd scrollback
cp .env.example .env            # set AI_MODEL and its API key (or Ollama), and TZ
docker compose up -d && docker compose exec api scrollback token    # prints your access code
```

If the pull says *unauthorized* or *not found*, Compose builds the image locally instead (10–30 minutes the first
time). The first save downloads about 6 GB of models, so it can take 10–20 minutes; later saves start right away.

Open http://localhost:47613 and sign in with that code. Postgres, migrations, the workers and daily backups are part of
the stack; the CUDA image, HTTPS (Cloudflare Tunnel or Caddy), volumes, upgrades and resource needs are in
[docs/self-hosting.md](docs/self-hosting.md). In Docker the AI runs through the `api` provider (API keys or Ollama),
since the provider CLIs aren't in the image.

## Setup on a Mac (once)

The native setup uses the Apple GPU for Whisper and the vision models, and works with every AI provider including the
CLIs. Requirements:

- An Apple Silicon Mac with 16 GB of RAM. `run.sh` starts two pipeline workers by default (each peaks at about 5 GB,
  plus about 2 GB for the API); on an 8 GB Mac put `REEL_WORKERS=1` in `backend/.env`.
- Docker Desktop, [uv](https://docs.astral.sh/uv/), Node 20+ and ffmpeg.
- Deno (`brew install deno`): yt-dlp needs it for YouTube downloads.
- cloudflared (`brew install cloudflared`), if you want to reach it from your phone
  ([below](#get-it-on-your-phone-cloudflare-tunnel)).
- One AI provider (the default is Claude Code signed in, so `claude` works in your terminal; see
  [Bring your own AI](#bring-your-own-ai)).

```bash
./deploy/run.sh            # first run creates backend/.env and prints your access code
```

Open http://localhost:47613 and sign in with the access code (it's also in `backend/.env` as `APP_TOKEN`).
`run.sh` creates `backend/.env` with a random `APP_TOKEN` and `SESSION_SECRET`; the app refuses to start without
both, so set them yourself if you write `.env` by hand. The first processed item downloads the models (Whisper,
Demucs, OCR, embeddings and reranker), about 6 GB, so it can take 10–20 minutes.

### Install it on your phone and browser

- **Android:** open your Scrollback address in Chrome, then ⋮ → **Install app**. Scrollback now appears in the share sheet
  (long-press it → **Pin** to keep it first). Shares made while your Mac is offline wait on the phone and sync later.
- **iPhone / iPad:** Share → **Add to Home Screen**, plus a small Apple Shortcut so Scrollback appears in the share sheet:
  [docs/ios-shortcut.md](docs/ios-shortcut.md).
- **Desktop:** the browser extension in [`extension/`](extension/README.md) (Chrome, Edge, Firefox): toolbar button,
  right-click "Save to Scrollback", and ⌥⇧S. It isn't in the browser stores yet: build it
  (`cd extension && npm install && npm run build`, or `npm run build:firefox`) and load `extension/.output/chrome-mv3`
  as an unpacked extension, or download the zip from the latest release
  ([steps](extension/README.md#install-from-source)).
- The app walks you through all of this on first sign-in (`/welcome`). What works where: [docs/browser-support.md](docs/browser-support.md).

### Run it as a background service

One command manages it (it appears as **scrollback** in System Settings › General › Login Items):

```bash
deploy/scrollback install     # start at login, keep running, restart if it stops
deploy/scrollback status      # API / worker / tunnel up?
deploy/scrollback logs        # follow data/logs/scrollback.log
deploy/scrollback restart     # after pulling new code
deploy/scrollback stop | start | uninstall
```

`deploy/run.sh` is what the service runs; use it directly only for a foreground session (Ctrl-C stops it).

To upgrade to a new release (backup, rebuild, restart, which applies database migrations, and how to roll back), see
[docs/upgrading.md](docs/upgrading.md).

### Get it on your phone (Cloudflare Tunnel)

The app listens only on `127.0.0.1:47613` (set `APP_PORT` in `backend/.env` to change it). A dedicated
Cloudflare tunnel gives it an HTTPS address, which Android needs to offer "Share to Scrollback".
It doesn't touch any other tunnel you run.

1. One-time sign-in: `cloudflared tunnel login` (opens the browser; pick the domain to use).
2. Create the tunnel and DNS record: `./deploy/create-tunnel.sh reels.yourdomain.com`
3. `deploy/scrollback restart` (or restart `./deploy/run.sh`). It starts the tunnel alongside the app and restarts it if it drops.
4. On the phone, open `https://reels.yourdomain.com` in **Chrome**, sign in with your access code, then ⋮ → **Install app**.
5. In Instagram, YouTube, X, Reddit, Chrome or Photos, tap **Share → Scrollback**.

The address is public, but every page and API call needs your access code. Keep it secret, or delete
`backend/.env`'s `APP_TOKEN` line and re-run `run.sh` to get a new one (`SESSION_SECRET` too, to sign out all devices).

### Instagram downloads (cookies)

Instagram often needs a logged-in session to download reels. Use a **spare account**, never your main one:

1. Log into the spare account in a desktop browser.
2. Export its cookies as `cookies.txt` (e.g. with the "Get cookies.txt LOCALLY" extension).
3. In the app, go to **Settings → Upload cookies.txt**.

When a reel fails with "Instagram blocked the download", upload fresh cookies and tap **Retry**.

### Reddit (free app key)

Reddit blocks anonymous API reads, so Reddit posts need a free app key:

1. Go to https://www.reddit.com/prefs/apps → **create another app…** → choose **script**, use any name, and set the redirect URI to `http://localhost`.
2. Put the ID (under the app name) and secret in `backend/.env` on a Mac, or `.env` in Docker:
   ```
   REDDIT_CLIENT_ID=...
   REDDIT_CLIENT_SECRET=...
   ```
3. Restart: `deploy/scrollback restart` on a Mac, `docker compose up -d` in Docker.

## Configure

Two files in `backend/`:

- **`scrollback.yaml`** — how Scrollback works: the AI provider and models, which pipeline steps run (and their
  options, per kind of save), Recall, the weekly digest, search thresholds, accepted kinds of saves, and your own
  prompt templates. Start from `cp scrollback.example.yaml scrollback.yaml` (every option, documented), or change it
  in the app under **Settings › Pipeline & AI**. Changes apply without a restart (to new saves; Reprocess for old ones).
- **`.env`** — secrets and machine settings: `APP_TOKEN`, `SESSION_SECRET` (both required), `DATABASE_URL`, API
  keys, Reddit keys. Anything set here (or in the environment) wins over the YAML. Changes here need a restart
  (`deploy/scrollback restart`, or `docker compose up -d` in Docker).

```yaml
# backend/scrollback.yaml
ai:
  provider: codex-cli
  models: {fast: gpt-5-codex-mini}
pipeline:
  steps:
    craft: {enabled: false}
    verify: {mode: check}
  per_source:
    web: {skip: [visual]}
recall: {daily_limit: 8}
```

`uv run python -m app.config check` validates it (unknown keys and bad values are named), `… show` lists every value
and where it comes from. Editors autocomplete it from `scrollback.schema.json`. The older `.env` names (`AI_PROVIDER`,
`AI_MODEL_*`, `WHISPER_MODEL`, `MAX_KEYFRAMES`, `SEARCH_MAX_DISTANCE`, …) keep working. Full guide:
[docs/configuration.md](docs/configuration.md); AI providers: [docs/providers.md](docs/providers.md); plugins (AI
providers, sources, pipeline steps): [docs/extending.md](docs/extending.md).

## Notes and limits

- Every saved item makes about 4–5 calls to your AI provider (`AI_PROVIDER`, see [docs/providers.md](docs/providers.md)): one to write its notes, a quick check of them with the fast model, one to link it to related saves, and for videos one on how it was made. The notes are re-written (one more call) only when the check finds them misleading. Automatic Deeper research adds up to 6 more per save (one fast call to plan, one per researched thing, at most 5), so budget about 10; `research.mode: manual` researches only when you tap Go deeper. Each Ask question makes two calls (plan the search, then answer), and topic summaries and the weekly digest one each. With a CLI provider these count against that plan's limits (Claude, ChatGPT, Google); with `api` they are billed per token by that service.
- X posts are read through the public fxtwitter API, because X itself requires a login. That service sees which post IDs you save.
- Deeper research is on by default (`research.mode: auto`): it sends short search queries about each save to public search engines (through [ddgs](https://github.com/deedy5/ddgs)), OpenAlex and Wikipedia, and reads the pages it finds. `research.mode: off` stops it; `research.engine: searxng` keeps web searches on your own SearXNG (OpenAlex and Wikipedia are still asked). See [docs/research.md](docs/research.md).
- Saved links that point to private or local addresses (`127.0.0.1`, `192.168.x.x`, other containers) are refused, so nobody who can save a link can make the server fetch your internal network. Set `ALLOW_PRIVATE_URLS=true` in `.env` to save pages from your LAN.
- Pages behind a login or paywall can't be read; they fail with a clear message. Pages that build their text with JavaScript need `pipeline.steps.fetch.render_js: auto` and the optional Playwright extra (`cd backend && uv sync --extra render && uv run playwright install chromium`); otherwise they fail with a message saying so.
- A long document (over `pipeline.steps.understand.direct_chars`, 60,000 characters by default) costs up to `max_chunks` + 1 calls (8 + 1 by default) to write its notes; the whole text is indexed for search and Ask either way. Old binary Office files (.doc, .xls, .ppt) aren't supported: save them as .docx/.xlsx/.pptx or PDF. GitHub allows 60 unauthenticated API calls an hour; set `GITHUB_TOKEN` in `backend/.env` (`.env` in Docker) for more.
- Changed a prompt or model? **Settings › Advanced › Re-run understanding** re-runs it on everything.

## Backups (Mac setup)

The database (notes, insights, Recall history, topics) is backed up daily to `data/backups/reel-YYYY-MM-DD.sql.gz`,
keeping 14 days. Media files live in `data/reels/`. Include the whole `data/` folder in Time Machine.

To restore a backup, stop Scrollback and replace the database with it:

```bash
deploy/scrollback stop
docker compose -f deploy/docker-compose.yml up -d db
docker compose -f deploy/docker-compose.yml exec -T db dropdb -U reel --force reel
docker compose -f deploy/docker-compose.yml exec -T db createdb -U reel reel
gunzip -c data/backups/reel-2026-12-02.sql.gz | docker compose -f deploy/docker-compose.yml exec -T db psql -q -U reel reel
deploy/scrollback start
```

With Docker, see [docs/self-hosting.md](docs/self-hosting.md#backups).

## Development

```bash
docker compose -f docker-compose.dev.yml up -d db       # test database on :5433
(cd backend && uv run pytest -q -m "not slow")          # drop -m "not slow" to run the real-model tests too
(cd frontend && npm test && npm run dev)                # dev server proxies /api to :47613
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide: tests, Conventional Commits and releases, and how
database migrations are written and checked.

## License

MIT. See [LICENSE](LICENSE).
