<p align="center">
  <img src="docs/brand/mark.svg" width="72" alt="Scrollback logo">
</p>

<h1 align="center">Scrollback</h1>

<p align="center">
  <b>Stop saving reels you'll never watch again.</b><br>
  Share a reel, video, podcast or article to your own server. Get back what it said, how it was edited,<br>
  and a one-minute daily quiz, so the things you save actually change what you do.
</p>

<p align="center">
  <a href="https://github.com/yadavnarun/scrollback/actions/workflows/ci.yml"><img src="https://github.com/yadavnarun/scrollback/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/yadavnarun/scrollback/releases/latest"><img src="https://img.shields.io/github/v/release/yadavnarun/scrollback?color=f04d2d" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/license-MIT-f04d2d" alt="MIT licence">
  <img src="https://img.shields.io/badge/self--hosted-Mac%20%C2%B7%20Linux%20%C2%B7%20Docker-1d1512" alt="Self-hosted on a Mac, Linux or Docker">
</p>

## What you get from a save

<table>
<tr>
<td width="25%" valign="top"><img src="docs/screenshots/steal.gif" width="200" alt="A saved slow-motion reel: the edit broken into techniques, each with what to do to recreate it"><br>
<b>Steal the edit.</b> Save a reel you admire; get the cuts, camera moves and grading, named and timestamped, with how to recreate each.</td>
<td width="25%" valign="top"><img src="docs/screenshots/podcast.gif" width="200" alt="A 42-minute podcast reduced to 12 key points, each with the minute it was said"><br>
<b>Skip the 40 minutes.</b> A long podcast or talk becomes the dozen points worth keeping, each with the moment it was said.</td>
<td width="25%" valign="top"><img src="docs/screenshots/ask.gif" width="200" alt="Asking 'what's the fastest way to get my first users?' and getting an answer that cites three saves"><br>
<b>Ask your saves.</b> "How do I get my first users?" gets an answer built from what you saved, citing each one.</td>
<td width="25%" valign="top"><img src="docs/screenshots/recall.gif" width="200" alt="A Recall card: question, answer, then 'Got it' schedules the next review days later"><br>
<b>Actually remember it.</b> One minute a day of questions from your own saves, spaced so they stick.</td>
</tr>
</table>

- **Brings in what you already saved:** your Instagram saved posts, YouTube playlists, browser bookmarks, Pocket,
  Raindrop and Readwise, hundreds at a time. [More](docs/importing.md)
- **Private by default:** it runs on your machine. Your library never leaves it; your AI provider only sees what
  it's asked to summarise.
- **Uses the AI you already have:** your Claude or ChatGPT plan (on a Mac), any API key, or a local Ollama.
- **Checks itself:** a second model verifies each key point against the source and drops what it can't support.
- **Grows with you:** cited research notes on what your saves mention, links and themes across your library, a graph
  (in the app or Obsidian), and shared vaults for family or a team.

Reads Instagram, YouTube, TikTok, X, Bluesky, Reddit, Hacker News, web pages, PDFs and Office files, podcasts, GitHub,
arXiv, Wikipedia, Google Docs and screenshots ([full list](docs/how-it-works.md#what-you-can-save)).

<sub>Recorded on the built-in sample library: made-up creators and free stock photos (credited in <code>backend/app/sample_assets/CREDITS.md</code>).</sub>

## Quick start (Docker)

Runs on Linux (CPU or NVIDIA), Windows with WSL 2, or a Mac. With Docker installed and running:

```bash
curl -fsSL https://raw.githubusercontent.com/yadavnarun/scrollback/main/install.sh | sh
```

It asks which AI to use and for its key, starts everything and prints your access code. Then open
http://localhost:47613 and sign in. Prefer to do it by hand? See [docs/self-hosting.md](docs/self-hosting.md#quick-start-docker).

> [!NOTE]
> **Before you start**
> - **Resources:** 8 GB of free RAM (10 GB+ for Docker Desktop) and about 25 GB of disk.
> - **First run downloads models:** about 3 GB, in the background as soon as it starts (often 10–20 minutes). The app
>   shows the progress, and saves made meanwhile finish by themselves once it's done. A removable sample library lets
>   you look around in the meantime.
> - **AI:** in Docker you need an API key or a local Ollama. See [Bring your own AI](#bring-your-own-ai).
> - **Instagram:** needs a `cookies.txt` from a spare account ([how](#instagram-downloads-cookies)).

GPU image, HTTPS, backups and upgrades: [docs/self-hosting.md](docs/self-hosting.md).

**On an Apple Silicon Mac**, the native setup is faster (it uses the Apple GPU) and works with your Claude, ChatGPT or
Google plan: `./deploy/run.sh`. See [docs/mac-setup.md](docs/mac-setup.md).

## Bring your own AI

Scrollback uses a model you already pay for. Set it with `AI_PROVIDER` in `.env` (`backend/.env` on a Mac).

| Provider | Uses | Works in |
|---|---|---|
| `api` (Docker default) | Any API key via [LiteLLM](https://github.com/BerriAI/litellm): OpenAI, Anthropic, Gemini, Azure, Ollama… | Docker and Mac |
| `claude-cli` (Mac default) | Your Claude plan, via [Claude Code](https://claude.com/claude-code) | Mac only |
| `codex-cli` | Your ChatGPT plan, via [Codex](https://developers.openai.com/codex) | Mac only |
| `antigravity-cli` · `gemini-cli` · `copilot-cli` | Your Google, Gemini or GitHub Copilot plan | Mac only |

Budget about **10 AI calls per save** (about 5 with `research.mode: manual`).
Details: [cost](docs/how-it-works.md#ai-calls-and-cost), [providers](docs/providers.md).

## Get it on your phone and browser

- **Android:** open your Scrollback address in Chrome → ⋮ → **Install app**. It appears in the share sheet.
- **iPhone / iPad:** Add to Home Screen, then tap **Get the Shortcut** in the setup step and paste the two answers
  it asks for. Share → Scrollback then works in every app ([details](docs/ios-shortcut.md)).
- **Desktop:** the browser extension for Chrome, Edge and Firefox. Download it from the
  [latest release](https://github.com/yadavnarun/scrollback/releases/latest) and load it unpacked
  ([steps](extension/README.md#install-from-source)).

Sharing from a phone needs an HTTPS address, e.g. a Cloudflare Tunnel
([Mac](docs/mac-setup.md#reach-it-from-your-phone-cloudflare-tunnel),
[Docker](docs/self-hosting.md#https-for-your-phone)). The app walks you through this on first sign-in.

## Instagram downloads (cookies)

Instagram usually blocks anonymous downloads. Use a **spare account**, never your main one:

1. Log into the spare account in a desktop browser.
2. Export its cookies as `cookies.txt` (e.g. with the "Get cookies.txt LOCALLY" extension).
3. In the app: **Settings → Upload cookies.txt**.

If a reel fails with "Instagram blocked the download", upload fresh cookies and tap **Retry**.

## Configure

- **`backend/scrollback.yaml`:** AI models, pipeline steps, Recall, search. Also editable in the app under
  **Settings › Pipeline & AI**. Start from `scrollback.example.yaml`.
- **`.env`:** secrets and machine settings (`APP_TOKEN`, `SESSION_SECRET`, API keys). Changes need a restart.

Full guide: [docs/configuration.md](docs/configuration.md). Plugins for providers, sources and steps:
[docs/extending.md](docs/extending.md).

## Privacy

Your library stays on your machine. Your AI provider sees what it's asked to summarise, and Deeper research sends
short search queries to public search engines (turn it off with `research.mode: off`).
[Details](docs/how-it-works.md#privacy)

## Try it with demo data

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 20+. On Linux, run `(cd backend && uv sync --extra cpu)` first.

```bash
docker compose -f docker-compose.dev.yml up -d db                 # Postgres + pgvector on :5433
docker compose -f docker-compose.dev.yml exec db createdb -U reel reel_demo
(cd frontend && npm ci && npm run build)
cd backend
export DATABASE_URL=postgresql+psycopg://reel:reel@localhost:5433/reel_demo DATA_DIR=../data-demo
uv run alembic upgrade head && uv run python scripts/seed_demo.py
APP_TOKEN=demo SESSION_SECRET=demo COOKIE_SECURE=false uv run uvicorn app.main:app --port 47699
```

Open http://localhost:47699 and sign in with `demo`. These values are for the local demo only.

Already installed? The welcome steps offer **Explore with a sample library**, which adds the same made-up items to
your own library, each marked *Sample*. Remove them in Settings › Your library.

## Docs

| | |
|---|---|
| [Self-hosting with Docker](docs/self-hosting.md) | [Setup on a Mac](docs/mac-setup.md) |
| [How it works](docs/how-it-works.md) | [Configuration](docs/configuration.md) |
| [AI providers](docs/providers.md) | [Plugins](docs/extending.md) |
| [Deeper research](docs/research.md) | [Graph and themes](docs/graph.md) |
| [Upgrading](docs/upgrading.md) | [Browser support](docs/browser-support.md) |

## Development

```bash
docker compose -f docker-compose.dev.yml up -d db       # test database on :5433
(cd backend && uv run pytest -q -m "not slow")
(cd frontend && npm test && npm run dev)                # proxies /api to :47613
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
