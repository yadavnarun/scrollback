# How it works

```mermaid
flowchart LR
  share["Share sheet · iOS Shortcut ·<br/>browser extension"] --> api["FastAPI"]
  api --> q[("Procrastinate queue<br/>(in Postgres)")]
  q --> w["Workers"]
  subgraph pipeline["Pipeline (per save)"]
    direction LR
    f[fetch] --> m[media] --> t[transcribe] & v[visual] --> u[understand] --> vf[verify] --> c[craft] --> i[index]
    u -. "notes shown" .-> app
  end
  w --> pipeline
  i --> db[("Postgres + pgvector")]
  db --> app["PWA: Today · Search · Ask · Recall · Browse"]
```

## The pipeline

Notes come first. As soon as the transcript and the frames are in, the model writes the summary and key points, and
the save shows them (on the share screen too) while it is still being refined: the notes are checked, the edit is
analysed and everything is filed, then it's marked ready. Two things run side by side within a save
(`pipeline.overlap`, on by default): frames and OCR on a second worker thread while Whisper transcribes on the main
one, and the edit analysis (craft) while the notes are written. On a Mac, with the measured step times (110 saves),
that puts the notes on screen after about 35–40 s instead of ~70 s, and the save is ready after about 60 s instead of
~86 s; saves without speech skip Whisper entirely.

| Step | What happens |
|---|---|
| **fetch** | yt-dlp for Instagram, YouTube and TikTok, fxtwitter for X, Bluesky's public API (no account needed), the Reddit and HN APIs, trafilatura for pages (optionally rendered with Playwright), public APIs for GitHub, GitLab, Gitea, arXiv, Wikipedia and Google Docs, markitdown / pdfminer.six / pypdf for documents. Links are routed by what the server actually sends back. |
| **media** | ffmpeg normalises the video. Long videos keep only frames. |
| **transcribe** | Silero VAD looks for speech in the original audio; with none (music, ambience) nothing is transcribed. Otherwise Whisper large-v3-turbo transcribes just the speech (MLX on a Mac, faster-whisper elsewhere), with at most one temperature retry. Demucs vocal separation runs only on an NVIDIA GPU by default (`separate_vocals`). YouTube videos over 15 minutes without creator subtitles use YouTube's automatic captions instead. Hindi is kept and translated. |
| **visual** | Alongside transcribe: TransNetV2 finds shot cuts, perceptual hashes drop duplicate frames, and OCR runs where on-screen text changes (RapidOCR; EasyOCR for Devanagari). |
| **understand** | The model writes the summary, key points, Recall questions, topics and tags as schema-checked JSON, steered by your profile. Long documents are summarised in parts first. The save shows these right away. |
| **verify** | A fast model checks each key point against the source and drops what it can't support. |
| **craft** | Started alongside understand: optical flow, cut rate and audio onsets, plus contact sheets the model reads, become named editing techniques with evidence. Reprocessing a save's notes reuses it when the video and words haven't changed. |
| **index** | Chunks are embedded with multilingual-e5-large (an int8 ONNX export, 0.56 GB) into pgvector, next to Postgres full-text. At search time a cross-encoder (bge-reranker-v2-m3, int8) keeps only meaning-only matches that are really about the query. [configuration.md](configuration.md#search-models) |
| **deeper** | After a save is ready, a background job looks up what it mentions (OpenAlex, web search, Wikipedia) and writes a cited note per thing. [research.md](research.md) |
| **themes** | Every few saves, near-duplicate tags are merged and the library graph is clustered into named themes. [graph.md](graph.md) |

## What you can save

Instagram reels, YouTube videos, TikTok videos (photo posts keep their caption and cover), X posts, Bluesky posts and
threads, Reddit threads, Hacker News posts, web pages, PDFs, Word / PowerPoint / Excel / EPUB / OpenDocument / RTF /
Markdown / CSV / JSON files, podcasts and other audio, GitHub / GitLab / Codeberg repos, issues and files, arXiv papers,
Wikipedia articles, public Google Docs / Slides / Sheets, screenshots and screen recordings.

- Scanned PDFs are OCR'd. Every page is searchable, and key points cite pages.
- Old binary Office files (.doc, .xls, .ppt) aren't supported. Save them as .docx / .xlsx / .pptx or PDF.
- Pages behind a login or paywall fail with a clear message. Pages that build their text with JavaScript need
  `pipeline.steps.fetch.render_js: auto` and the Playwright extra
  (`cd backend && uv sync --extra render && uv run playwright install chromium`).
- GitHub allows 60 anonymous API calls an hour. Set `GITHUB_TOKEN` for more.

## AI calls and cost

| Action | Calls |
|---|---|
| A save | 4–5: notes, a check with the fast model, links to related saves, and for videos how it was made. One more if the check finds the notes misleading. |
| Deeper research (automatic) | Up to 6 more per save, all with the fast model: one to plan, one per thing researched (at most 5, three at a time). |
| A long document | Up to `max_chunks` + 1 (9 by default) to write its notes, when it's over 60,000 characters. |
| An Ask question | 2: plan the search, then answer. |
| A topic summary or weekly digest | 1 each. |

So budget about 10 calls per save. To halve it, set `research.mode: manual` (Settings › Pipeline › Deeper) and
research only when you tap **Go deeper**. With a CLI provider these count against your plan's limits; with `api` they
are billed per token, and with Claude models the instructions part of each prompt is cached (repeat calls pay a tenth
for it).

## Privacy

Everything runs on your machine except:

- **Your AI provider** sees the text and frames it's asked about.
- **X posts** are read through the public fxtwitter API, which sees the post IDs you save.
- **Bluesky posts** are read through Bluesky's public API (`public.api.bsky.app`), which sees the posts you save.
- **Deeper research** sends short search queries about each save to public search engines (via
  [ddgs](https://github.com/deedy5/ddgs)), OpenAlex and Wikipedia. `research.mode: off` stops it;
  `research.engine: searxng` keeps web searches on your own SearXNG.

Links to private or local addresses (`127.0.0.1`, `192.168.x.x`, other containers) are refused, so nobody who can
save a link can make the server probe your network. Set `ALLOW_PRIVATE_URLS=true` to save pages from your LAN.

## Built with

| Concern | Tool |
|---|---|
| Web app | React · Vite PWA · Tailwind v4 · [shadcn/ui](https://ui.shadcn.com) · TanStack Query · Motion |
| Browser extension | [WXT](https://wxt.dev) (Chrome, Edge, Firefox) |
| API & data | FastAPI · SQLAlchemy 2 · Alembic · Postgres 17 + pgvector |
| Jobs | [Procrastinate](https://procrastinate.readthedocs.io) (Postgres-native queue) |
| Spaced repetition | [FSRS](https://github.com/open-spaced-repetition/py-fsrs) |
| Research | [OpenAlex](https://openalex.org) · [ddgs](https://github.com/deedy5/ddgs) / [SearXNG](https://github.com/searxng/searxng) · Wikipedia |
| AI | Official CLIs · LiteLLM · Instructor |
| Documents | [markitdown](https://github.com/microsoft/markitdown) · pdfminer.six · pypdf · trafilatura · optional Playwright |
| Media & ML | yt-dlp · ffmpeg · TransNetV2 · OpenCV · librosa · RapidOCR / EasyOCR · Demucs · Silero VAD · MLX Whisper · faster-whisper · fastembed |
| Quality | [Inspect AI](https://inspect.aisi.org.uk) evals · pytest against real Postgres · Vitest · axe-core |
