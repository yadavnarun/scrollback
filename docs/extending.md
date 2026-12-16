# Extending Scrollback

Scrollback's plugin points are all standard Python
[entry points](https://packaging.python.org/en/latest/specifications/entry-points/), so an extension is just a
package you add to the backend's environment, then restart the app and worker:

```bash
cd backend && uv add <package>        # or a local checkout: uv add ../path/to/plugin
deploy/scrollback restart
```

Use `uv add` rather than `uv pip install`: `deploy/run.sh` runs `uv sync` on every start, which removes anything
that isn't in `pyproject.toml`. In Docker, build a small image with your plugins on top of Scrollback's
([self-hosting.md](self-hosting.md#plugins)).

| Entry-point group | Adds | Guide |
|---|---|---|
| `scrollback.providers` | An AI backend, selected with `AI_PROVIDER=<name>` | [providers.md](providers.md#writing-a-provider-plugin) |
| `scrollback.sources` | A new kind of link Scrollback can save (and how to download it) | below |
| `scrollback.steps` | A processing step every save goes through (configurable in scrollback.yaml and the app) | [below](#step-plugins) |
| `scrollback.transcribers` | A speech-to-text engine, selected with `pipeline.steps.transcribe.engine` | [below](#transcription-engine-plugins) |
| `scrollback.searchers` | A web search backend for Deeper: `search(query, n) -> list[app.research.search.Hit]`; select it with `research.engine: <name>` | [research.md](research.md#extend) |
| `scrollback.hosts` | A website read through its own API instead of its page (saved links stay `web` / `document` items) | [below](#host-strategies) |

## Source plugins

Built-in sources: Instagram, YouTube, TikTok, X, Bluesky, Reddit, Hacker News, any web page (articles), documents (PDF, Office,
EPUB, … from a link or an upload), audio files, plus uploaded images, videos and saved notes. Link parsing lives in `backend/app/sources.py`; download code in
`backend/app/pipeline/fetchers.py`; the registry tying them together in `backend/app/pipeline/source_registry.py`.

A source plugin is an object with:

```python
kind: str                                       # stored on each saved item, max 20 chars, e.g. "mastodon"
def match(self, url: str) -> ParsedSource | None
    # Claim a URL: return ParsedSource(kind, dedupe_key, canonical_url), or None to pass.
def fetcher(self, ctx: SourceContext) -> Downloader
    # Return an object with download(url, dest_dir, cookies) -> DownloadResult.
```

`SourceContext` gives you a shared `httpx.Client` (`ctx.http`), the app settings (`ctx.settings`) and the
built-in article fetcher (`ctx.web`, handy when a post links out to an article).

`DownloadResult` (`backend/app/pipeline/fetch.py`) is what the rest of the pipeline consumes: set `video_path` for
something to transcribe and analyse frame by frame, `body_text` / `title` for text, `image_paths` for pictures
(saved into `dest_dir`), and `uploader_handle` / `uploader_name` / `posted_at` / counts when known. Everything after
the download (transcription, OCR, AI understanding, search) works unchanged.

If your source links to a file, `ctx.web.fetch_routed(url, dest_dir)` reads it like any shared link (a PDF comes back as
a document result with `kind="document"`, an MP3 as `kind="audio"`) — useful for "download" links behind an API.

Raise `app.pipeline.fetch.DownloadFailed("message")` for permanent failures (shown to the user) and
`TemporaryFailure` for things worth retrying later.

### Example: Mastodon posts

```toml
# pyproject.toml
[project]
name = "scrollback-source-mastodon"
version = "0.1.0"

[project.entry-points."scrollback.sources"]
mastodon = "scrollback_source_mastodon:MastodonSource"
```

```python
# scrollback_source_mastodon/__init__.py
import re

from app.pipeline.fetch import DownloadFailed, DownloadResult
from app.sources import ParsedSource

POST = re.compile(r"^https://(?P<host>[\w.-]+)/@(?P<user>[\w.]+)/(?P<id>\d+)")


class MastodonFetcher:
    def __init__(self, http):
        self.http = http

    def download(self, url, dest_dir, cookies):
        m = POST.match(url)
        r = self.http.get(f"https://{m['host']}/api/v1/statuses/{m['id']}")
        if r.status_code != 200:
            raise DownloadFailed("That Mastodon post isn't available.")
        post = r.json()
        return DownloadResult(video_path=None, body_text=re.sub(r"<[^>]+>", " ", post["content"]),
                              uploader_handle=post["account"]["acct"], uploader_name=post["account"]["display_name"])


class MastodonSource:
    kind = "mastodon"

    def match(self, url):
        m = POST.match(url)
        if not m:
            return None
        return ParsedSource("mastodon", f"mastodon:{m['host']}:{m['id']}", m.group(0))

    def fetcher(self, ctx):
        return MastodonFetcher(ctx.http)
```

Rules:

- Built-in kinds win and can't be reused. Plugins are only asked about links that would otherwise be saved as a
  generic web page, in install order; the first `match` that returns a `ParsedSource` claims the link.
- The entry point may name the plugin object, its class, or a zero-argument factory.
- A plugin that fails to load, match or build its fetcher is logged and skipped; it never breaks saving links.
- The web app shows unknown kinds with a generic look; the item itself works everywhere (search, Ask, Recall).

Tests: `backend/tests/test_source_registry.py` shows how to test a plugin without installing it (it fakes the entry
points).


## Host strategies

A host strategy teaches the generic link reader (`WebFetcher`, used for every `web` link) to read one website
through its API instead of scraping its pages, without inventing a new kind of item. The built-ins live in
`backend/app/pipeline/hosts.py`: GitHub, GitLab, Gitea/Forgejo (Codeberg), arXiv, Wikipedia and public Google
Docs/Slides/Sheets. Each one is an object with:

```python
name: str
def match(self, url: str, web) -> bool
def fetch(self, url: str, web, dest_dir: Path) -> DownloadResult | None
    # None = "not mine after all" (rate limit, an unexpected page): the page is read the normal way.
    # Raise DownloadFailed("plain words") when the link can't be saved (private repo, non-public doc).
```

`web` is the `WebFetcher`: `web.http` (shared `httpx.Client`), `web.api(url, accept=…, headers=…)` (a GET with
Scrollback's honest user agent; returns the response whatever its status, or None when unreachable),
`web.fetch_routed(url, dest_dir, title=…)` (read any page or file by its real content type: a PDF becomes a
document result, an MP3 an audio result) and `web.opt(name, default)` (the `pipeline.steps.fetch` options). An
exception other than `DownloadFailed` is logged and the page is read normally, so a broken strategy never blocks a
save. Return `kind="web"` results for pages, and set `uploader_handle` / `creator_url` / `creator_platform="web"` to
file the save under its author.

Installed strategies are asked before the built-ins, so a plugin can also take over a built-in host:

```toml
# pyproject.toml
[project.entry-points."scrollback.hosts"]
sourcehut = "scrollback_sourcehut:SourceHut"
```

```python
# scrollback_sourcehut/__init__.py
from urllib.parse import urlsplit

from app.pipeline.fetch import DownloadResult


class SourceHut:
    name = "sourcehut"

    def match(self, url, web):
        return urlsplit(url).hostname == "git.sr.ht" and urlsplit(url).path.count("/") >= 2

    def fetch(self, url, web, dest_dir):
        owner, repo = urlsplit(url).path.strip("/").split("/")[:2]
        r = web.api(f"https://git.sr.ht/{owner}/{repo}/blob/HEAD/README.md")
        if r is None or r.status_code != 200:
            return None  # read the page instead
        return DownloadResult(video_path=None, kind="web", title=f"{owner}/{repo}", body_text=r.text,
                              uploader_handle=f"git.sr.ht/{owner}", creator_platform="web")
```

Adding a built-in host is the same object appended to `BUILTIN_HOSTS` in `hosts.py`, with tests using
`httpx.MockTransport` (see `backend/tests/test_documents.py`).

## Step plugins

The pipeline (`fetch → media → transcribe → visual → understand → verify → craft → index`) is a registry of step
objects (`backend/app/pipeline/registry.py`). The worker builds each save's step list from the registry plus the
config (`pipeline.steps.<name>.enabled`, `pipeline.per_source.<kind>.skip`; see [configuration.md](configuration.md)),
so a plugin step can be switched on/off, configured and skipped per kind like a built-in one, in YAML and in
Settings › Pipeline.

A step is an object (or class, or zero-argument factory) with:

```python
name: str                       # [a-z][a-z0-9_]*, max 20 chars; shown as the item's current_step while it runs
label: str                      # "TL;DR" — shown in the app
description: str                # one line for Settings › Pipeline
after: tuple[str, ...] = ()     # run after these steps …
before: tuple[str, ...] = ()    # … and before these (unknown names are ignored)
order: int = 100                # tie-break; with no constraints a plugin runs after `index`
requires: tuple[str, ...] = ()  # skip this step for a save when one of these is off/skipped for it
Options: type[StepOptions]      # pydantic model of its options → pipeline.steps.<name> (defaults: just `enabled`)
failure: str                    # what the owner sees if it raises (optional)
def applies_to(self, item, options) -> bool   # optional; checked right before it runs
def run(self, ctx: StepContext) -> None       # do the work; raise to fail the save at this step (Retry resumes here)
starts_with: str | None = None  # optional: when that earlier step starts, call `begin` …
def begin(self, ctx) -> Future | None         # … to start the database-free part early (e.g. on
                                              #     registry.side_lane()); `run` then gets it as ctx.pending
```

Built-ins use `starts_with` to overlap work (`visual` with `transcribe`, `craft` with `understand`; config
`pipeline.overlap`). `begin` must not touch the database: read what it needs from `ctx.item` first and hand plain
values to the background work; `run` writes the result. With overlap off, or when the item resumes at the step,
`ctx.pending` is `None` and `run` does everything itself.

`StepContext` has `session` (SQLAlchemy; the worker commits after the step), `item` (the `Reel` row),
`storage` (files under `data/reels/<id>/`), `deps` (fetchers, transcriber, OCR, AI clients, embedder),
`options` (your validated `Options`) and `settings` (the whole config). For AI calls use `app.ai.structured(...)`, and
put your prompt in a template rendered with `app.prompts.render` if you want it overridable.

### Example: a one-line TL;DR after the notes are written

```toml
# pyproject.toml
[project]
name = "scrollback-step-tldr"
version = "0.1.0"

[project.entry-points."scrollback.steps"]
tldr = "scrollback_step_tldr:TldrStep"
```

```python
# scrollback_step_tldr/__init__.py
from pydantic import Field

from app.pipeline.registry import Step, StepOptions


class TldrOptions(StepOptions):
    max_words: int = Field(12, ge=3, le=40, description="Longest TL;DR, in words.")


class TldrStep(Step):
    name, label = "tldr", "TL;DR"
    description = "A one-line TL;DR from the summary."
    after, before, requires = ("understand",), ("verify",), ("understand",)
    Options = TldrOptions

    def applies_to(self, item, options):
        return bool(item.summary)

    def run(self, ctx):
        words = ctx.item.summary.split()[: ctx.options.max_words]
        ctx.item.features = {**(ctx.item.features or {}), "tldr": " ".join(words)}
```

```yaml
# scrollback.yaml
pipeline:
  steps:
    tldr: {max_words: 8}
  per_source:
    image: {skip: [tldr]}
```

Rules:

- Built-in names can't be reused; a plugin that fails to load, has a bad name, or forms an ordering cycle is logged
  and skipped (the rest of the pipeline is unaffected).
- Unknown option keys are rejected at start-up, like any other config key, and the plugin's options appear in the
  JSON Schema (`uv run python -m app.config schema`) and in the app.
- The app's progress dots know the built-in step names; a plugin step shows as "Processing…" while it runs.
- Tests: `backend/tests/test_step_registry.py` fakes the entry points and runs a plugin step through the pipeline.


## Transcription engine plugins

The `transcribe` step's engine (`pipeline.steps.transcribe.engine`: `auto`, `mlx-whisper`, `faster-whisper`, `api`)
comes from a small registry in `backend/app/pipeline/transcribers.py`, so another speech-to-text backend
(whisper.cpp, a self-hosted server, a cloud API that LiteLLM doesn't cover) is a plugin. An engine is an object (or
class, or zero-argument factory) with:

```python
name: str                                   # what `engine:` names: [a-z0-9_-], e.g. "whisper-cpp"
description: str                            # one line
def available(self) -> str | None           # None if it can run here, else why not (shown in the item's error)
def create(self, options, cleaner)          # -> an object with transcribe(wav: Path) -> Transcript
```

`options` are the transcribe step's options (`model`, `language`, `device`, …); `cleaner` is the shared
`AudioCleaner` (Demucs + Silero VAD). The easy way to write the transcriber is to subclass
`app.pipeline.transcribe.SpeechRegionTranscriber` and implement only `_recognise(audio, clips)`: `audio` is the
vocals as 16 kHz mono float32, `clips` the speech regions `[(start_s, end_s), …]`, and you return
`(segments, language)` where each segment is `{"start", "end", "text"}` in seconds (add `avg_logprob` /
`no_speech_prob` if your engine has them, to drop low-confidence lines). Music removal, skipping music-only audio and
hallucination filtering then come for free, and the result has the same shape as the built-in engines'.

### Example: a whisper.cpp server

```toml
# pyproject.toml
[project]
name = "scrollback-whisper-cpp"
version = "0.1.0"

[project.entry-points."scrollback.transcribers"]
whisper-cpp = "scrollback_whisper_cpp:WhisperCppEngine"
```

```python
# scrollback_whisper_cpp/__init__.py
import io

import httpx

from app.pipeline.transcribe import SpeechRegionTranscriber, _write_pcm


class WhisperCppTranscriber(SpeechRegionTranscriber):
    """whisper.cpp's `whisper-server` (POST /inference), one request per speech region."""

    def __init__(self, url, cleaner, language=None):
        super().__init__(cleaner, language)
        self.url = url

    def _recognise(self, audio, clips):
        segments, lang = [], None
        for start, end in clips:
            buf = io.BytesIO()
            _write_pcm(buf, audio[int(start * 16000):int(end * 16000)], 16000)
            r = httpx.post(f"{self.url}/inference", files={"file": ("a.wav", buf.getvalue())},
                           data={"response_format": "verbose_json", "language": self.language or "auto"}, timeout=300)
            r.raise_for_status()
            out = r.json()
            lang = lang or out.get("language")
            segments += [{"start": start + s["start"], "end": start + s["end"], "text": s["text"]}
                         for s in out.get("segments", [])]
        return segments, lang


class WhisperCppEngine:
    name = "whisper-cpp"
    description = "A whisper.cpp server (WHISPER_CPP_URL)."

    def available(self):
        import os

        return None if os.environ.get("WHISPER_CPP_URL") else "set WHISPER_CPP_URL"

    def create(self, options, cleaner):
        import os

        return WhisperCppTranscriber(os.environ["WHISPER_CPP_URL"], cleaner, options.language)
```

```yaml
# scrollback.yaml
pipeline:
  steps:
    transcribe: {engine: whisper-cpp}
```

A hosted API with an OpenAI-style `/audio/transcriptions` endpoint (OpenAI, Groq, Azure, Deepgram, a self-hosted
faster-whisper server) needs no plugin: use `engine: api` with `api_model` / `api_base` (LiteLLM).

Rules:

- Built-in names (`auto`, `mlx-whisper`, `faster-whisper`, `api`) can't be reused; a plugin that fails to load is
  logged and skipped. Installed engines appear in the JSON Schema and in Settings › Pipeline's engine list.
- The engine's transcriber is built once per worker process and rebuilt only when `engine`, `model`, `device`,
  `compute_type`, `beam_size` or an `api_*` option changes (not for `language`, which is set on it per save).
- Tests: `backend/tests/test_transcribers.py` fakes the entry points and runs engines without real models.

