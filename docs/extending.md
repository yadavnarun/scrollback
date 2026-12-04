# Extending Scrollback

Scrollback has four plugin points, all standard Python
[entry points](https://packaging.python.org/en/latest/specifications/entry-points/), so an extension is just a
package you install into the backend's environment (`cd backend && uv pip install <package>`), then restart the
app and worker.

| Entry-point group | Adds | Guide |
|---|---|---|
| `scrollback.providers` | An AI backend, selected with `AI_PROVIDER=<name>` | [providers.md](providers.md#writing-a-provider-plugin) |
| `scrollback.sources` | A new kind of link Scrollback can save (and how to download it) | below |
| `scrollback.steps` | A processing step every save goes through (configurable in scrollback.yaml and the app) | [below](#step-plugins) |
| `scrollback.transcribers` | A speech-to-text engine, selected with `pipeline.steps.transcribe.engine` | [below](#transcription-engine-plugins) |

## Source plugins

Built-in sources: Instagram, YouTube, X, Reddit, Hacker News, any web page (articles), plus uploaded images,
videos and saved notes. Link parsing lives in `backend/app/sources.py`; download code in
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


## Step plugins

The pipeline (`fetch → media → visual → transcribe → craft → understand → verify → index`) is a registry of step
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
```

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

