# Self-hosting

Scrollback runs in three ways. They share the same code, database and configuration; what differs is where the
models run.

| | Mac native | Docker, CPU | Docker, NVIDIA GPU |
|---|---|---|---|
| Runs on | Apple Silicon Mac | Any Linux (amd64 / arm64), Windows (WSL 2), Mac | Linux amd64 + NVIDIA GPU |
| Install | `./deploy/run.sh`, `deploy/scrollback install` ([Mac setup](mac-setup.md)) | `docker compose up -d` | `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d` |
| Speech to text | MLX Whisper on the Apple GPU | faster-whisper, int8 on the CPU | faster-whisper, float16 on the GPU |
| Shot detection, vocal separation, EasyOCR | Apple GPU (MPS) | CPU | GPU (CUDA) |
| AI provider | Any: the CLIs (`claude`, `codex`, …) or `api` | `api` (API keys, Ollama) | `api` (API keys, Ollama) |
| Image | — | `ghcr.io/yadavnarun/scrollback:latest` | `ghcr.io/yadavnarun/scrollback:cuda` |

On an Apple Silicon Mac, the native setup is the fast one: Docker on a Mac can't use the Apple GPU.

## Quick start (Docker)

```bash
curl -fsSL https://raw.githubusercontent.com/yadavnarun/scrollback/main/install.sh | sh
```

The installer checks Docker, puts `docker-compose.yml` and `.env` in `~/scrollback`, asks which AI to use (OpenAI,
Anthropic, Gemini or Ollama) and its key, starts the stack and prints your access code. Run it again to update; your
`.env` is kept. Without prompts: `SCROLLBACK_AI=openai OPENAI_API_KEY=sk-... sh install.sh` (see the top of
[install.sh](../install.sh) for the options).

By hand, from a clone:

```bash
git clone https://github.com/yadavnarun/scrollback && cd scrollback
cp .env.example .env              # set AI_MODEL and its key (e.g. OPENAI_API_KEY), and TZ
docker compose up -d && docker compose exec api scrollback token
```

Open http://localhost:47613 and sign in with the access code. When the worker starts it downloads the models
(Whisper, Demucs, OCR, embeddings and reranker: about 6 GB) into the `models` volume in the background, which often
takes 10–20 minutes. Today and the item page show the progress ("Getting ready: Downloading models: 2.1 / 6.0 GB");
a save made meanwhile waits for the models it needs, then finishes by itself. Later saves start right away.

`docker compose up -d` pulls the published image. If the pull says *unauthorized* or *not found*, Compose builds the
image locally instead (10–30 minutes the first time). To build it from your checkout on purpose: `docker compose build`
(add `SCROLLBACK_TARGET=cuda` to `.env` for the GPU image).

After editing `.env`, run `docker compose up -d` again: it recreates the containers that use it.
`docker compose restart` keeps the old values.

## What runs

| Service | What | Notes |
|---|---|---|
| `db` | Postgres 17 + pgvector | Not published on the host (uncomment `ports` to reach it) |
| `migrate` | `alembic upgrade head` under a Postgres advisory lock, then exits | `api` and `worker` start only after it succeeds |
| `api` | The web app and API (uvicorn) | `127.0.0.1:47613` by default (`APP_BIND`, `APP_PORT`) |
| `worker` | `REEL_WORKERS` pipeline processes (default 1), each restarted if it crashes | Health = its heartbeat file |
| `backup` | A daily `pg_dump` into the `data` volume, 14 kept | Same files as the Mac setup's backups |
| `tunnel` | Cloudflare Tunnel (profile `tunnel`, off by default) | [HTTPS](#https-for-your-phone) |

All app containers run as the unprivileged `app` user (uid 10001). The image starts as root only to make the volumes
writable, then drops to `app` (set `PUID` / `PGID` in `.env` to match the owner of a bind-mounted folder).

## Resources

| | Minimum | Comfortable |
|---|---|---|
| RAM | 8 GB (1 worker) | 12 GB, + ~5 GB per extra worker |
| CPU | 4 cores | 8+ cores |
| Disk | ~6 GB image + ~6 GB models | + your library (videos are kept as small 480p copies) |
| GPU (optional) | NVIDIA, 6 GB VRAM, driver ≥ 560 | 8 GB+ VRAM |

Each worker process loads its own models (Whisper large-v3-turbo, Demucs, TransNetV2, OCR, the embedding model), so
RAM, not CPU, usually limits `REEL_WORKERS`: measured, one worker peaks at about 5 GB with the defaults, and the API
holds about 2 GB (search embedder and reranker; up to ~3.5 GB while loading). If a worker is killed for lack of
memory it restarts and picks the save up again, but it will keep failing on a machine that's too small.

**Docker Desktop (Mac, Windows)** gives its VM only part of your RAM by default. Raise Settings › Resources › Memory
to 10 GB or more (the API needs about 2–3.5 GB and one worker peaks at about 5 GB), plus 5 GB per extra worker.

Measured on 12 CPU cores (arm64, Docker), with models already downloaded: transcribing a 20-second clip with 19 s of
speech takes about 18 s with the defaults (Demucs + large-v3-turbo, beam 5), and about 8 s with
`separate_vocals: false` and `beam_size: 1`; shot detection and OCR (`visual`) take 20–50 s. A fresh install also
downloads about 6 GB of models first. A GPU or the native Mac setup is several times faster. To trade some accuracy for speed
on a small machine:

```yaml
# config/scrollback.yaml
pipeline:
  steps:
    transcribe:
      model: small             # or base; large-v3-turbo is the default
      beam_size: 1             # greedy decoding
      separate_vocals: "off"   # skip Demucs (already the default without an NVIDIA GPU)
```

Or hand transcription to a service and skip local Whisper entirely (`engine: api`, see
[configuration.md](configuration.md#speech-to-text-engines)).

## Volumes and files

| Where | Holds | Back it up? |
|---|---|---|
| `db` volume | The database: notes, key points, Recall history, topics, search index | Yes: the `backup` service dumps it daily |
| `data` volume (`/data`) | Media (videos, frames, thumbnails), `backups/`, the generated access code (`secrets.env`), cookies | Yes |
| `models` volume (`/models`) | Downloaded models (Hugging Face, Torch, EasyOCR, fastembed caches) | No: re-downloaded when missing |
| `./config` (`/config`) | `scrollback.yaml` and your prompt templates | Yes (it's small) |
| `.env` | Secrets, API keys, ports | Yes, privately |

`config/scrollback.yaml` is the same file as `backend/scrollback.yaml` in the native setup
([configuration.md](configuration.md)); the app's **Settings › Pipeline & AI** writes it, and changes apply without
a restart. It's optional: start from `backend/scrollback.example.yaml` if you want one.

## AI providers

The provider CLIs (`claude`, `codex`, `agy`, `gemini`, `copilot`) are not in the image: they sign in with a browser
and keep credentials in your home folder, which doesn't suit a server. In Docker use `AI_PROVIDER=api`, which talks to
any model through [LiteLLM](https://docs.litellm.ai/docs/providers) with an API key ([providers.md](providers.md)):

```bash
# .env
AI_PROVIDER=api
AI_MODEL_PIPELINE=anthropic/claude-sonnet-4-5
AI_MODEL_FAST=anthropic/claude-haiku-4-5
ANTHROPIC_API_KEY=sk-ant-...
```

**Ollama on the same machine** (free, private): point `AI_API_BASE` at the host. The Compose file maps
`host.docker.internal` to the host on every platform, so this works on Linux too:

```bash
# .env
AI_MODEL_PIPELINE=ollama/qwen2.5vl
AI_MODEL=ollama/llama3.1
AI_API_BASE=http://host.docker.internal:11434
```

(Ollama must listen beyond localhost: `OLLAMA_HOST=0.0.0.0`.)

**If you insist on a CLI**, build your own image on top and mount the CLI's sign-in. For Claude Code:

```dockerfile
# Dockerfile.claude
FROM ghcr.io/yadavnarun/scrollback:latest
RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm && rm -rf /var/lib/apt/lists/* \
 && npm install -g @anthropic-ai/claude-code
```
```yaml
# docker-compose.override.yml
services:
  api: &cli
    build: {context: ., dockerfile: Dockerfile.claude}
    image: scrollback-claude
    volumes: ["~/.claude:/home/app/.claude", "~/.claude.json:/home/app/.claude.json"]
  worker: *cli
```

Sign in once on the host (`claude`), set `AI_PROVIDER=claude-cli`, and keep in mind the mounted folder holds a live
credential. The same pattern works for `codex` (`~/.codex`).

## Plugins

Plugins (AI providers, sources, steps, transcription engines, searchers; see [extending.md](extending.md)) have to
be installed into the image's Python environment. Build a small image on top, the same way as for a CLI:

```dockerfile
# Dockerfile.plugins
FROM ghcr.io/yadavnarun/scrollback:latest
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
RUN uv pip install --python /opt/venv/bin/python scrollback-provider-echo   # your plugin packages
```
```yaml
# docker-compose.override.yml
services:
  migrate: &plugins
    build: {context: ., dockerfile: Dockerfile.plugins}
    image: scrollback-plugins
  api: *plugins
  worker: *plugins
```

Then `docker compose up -d --build`. Rebuild after each upgrade (`docker compose build --pull && docker compose up
-d`), since the base image changes. To combine this with a CLI, put both into one Dockerfile.

## Speech to text and GPUs

`pipeline.steps.transcribe.engine` picks the engine; the default `auto` means MLX Whisper on an Apple Silicon Mac and
faster-whisper everywhere else, so the Docker images need no configuration. `device` (`auto`, `cpu`, `cuda`, `mps`) on
the `transcribe` and `visual` steps chooses where the PyTorch models run; `auto` takes an NVIDIA GPU when there is one.
Details: [configuration.md](configuration.md#speech-to-text-engines).

**NVIDIA GPU.** Requirements on the host: the NVIDIA driver (≥ 560, for CUDA 12.6) and the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
Then:

```bash
echo "SCROLLBACK_IMAGE=ghcr.io/yadavnarun/scrollback:cuda" >> .env
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d
docker compose exec worker python -c "import torch, ctranslate2; print(torch.cuda.is_available(), ctranslate2.get_cuda_device_count())"
```

`docker-compose.gpu.yml` reserves the GPUs for the worker with Compose's `deploy.resources.reservations.devices`
(`count: all`, or `device_ids: ["0"]` for one card). The `api` doesn't need a GPU. The `cuda` image carries CUDA 12
and cuDNN 9 (what CTranslate2 needs) and PyTorch built for CUDA 12.6.

## HTTPS for your phone

Android only offers "Share to Scrollback" for an installed app served over HTTPS. The iOS Shortcut
([ios-shortcut.md](ios-shortcut.md)) also works over plain http on your own network, but use HTTPS to reach the server
from anywhere else, since the token travels in a header. Two easy ways:

**Cloudflare Tunnel** (no open ports, works behind NAT). In the Cloudflare dashboard: Zero Trust › Networks › Tunnels
› Create a tunnel (Cloudflared), copy its token, and add a public hostname (e.g. `recall.example.com`) with the
service `http://api:8000`. Then:

```bash
# .env
CLOUDFLARE_TUNNEL_TOKEN=eyJ...
COOKIE_SECURE=true
```
```bash
docker compose --profile tunnel up -d
```

**Caddy** (your own domain pointing at this machine, ports 80 and 443 open): Caddy gets and renews the certificate.

```yaml
# docker-compose.override.yml
services:
  caddy:
    image: caddy:2
    restart: unless-stopped
    ports: ["80:80", "443:443"]
    volumes: ["./Caddyfile:/etc/caddy/Caddyfile:ro", "caddy:/data"]
volumes:
  caddy:
```
```
# Caddyfile
recall.example.com {
    reverse_proxy api:8000
}
```

Set `COOKIE_SECURE=true` once it's served over HTTPS. Tailscale (`tailscale serve`) is another option if you only
use Scrollback from your own devices. The address is public with a tunnel or Caddy, but every page and API call needs
your access code.

The API trusts `X-Forwarded-*` headers (the client's real address, used to rate-limit failed sign-ins) only from
`127.0.0.1` and Docker's private networks (`FORWARDED_ALLOW_IPS=127.0.0.1,172.16.0.0/12`), which covers the tunnel
and a Caddy container in the same Compose project. If your proxy runs somewhere else, set `FORWARDED_ALLOW_IPS` in
`.env` to its address. Never set it to `*` while the API port is reachable without the proxy, or clients can pretend
to be any address.

## Backups

The `backup` service writes `backups/reel-YYYY-MM-DD.sql.gz` into the `data` volume once a day and keeps 14, like the
Mac setup (Settings shows the latest). A backup right now, to the current folder:

```bash
docker compose exec -T db pg_dump -U reel reel | gzip > "scrollback-$(date +%F-%H%M).sql.gz"
```

Media is in the `data` volume. To copy all of it (and the daily dumps) out:

```bash
docker run --rm -v scrollback_data:/data -v "$PWD":/out debian:bookworm-slim tar czf /out/scrollback-data.tgz -C /data .
```

(The volume is named `<project>_data`; the project is the folder name unless you pass `-p`. `docker volume ls`
lists them.)

**Restore** into a fresh database:

```bash
docker compose down                                  # keep the volumes
docker volume rm scrollback_db                       # only if you're replacing the database
docker compose up -d db
gunzip -c scrollback-2026-12-05-0900.sql.gz | docker compose exec -T db psql -U reel reel
docker compose up -d
```

## Upgrades

```bash
docker compose exec -T db pg_dump -U reel reel | gzip > "pre-upgrade-$(date +%F-%H%M).sql.gz"
docker compose pull          # or, from a checkout: git pull && docker compose build
docker compose up -d
docker compose logs migrate  # "database is up to date"
```

Most upgrades download a few MB: the image's large layers (system packages, Python, PyTorch) are shared between
releases and change only when a dependency does.

`migrate` runs on every `up` and applies new migrations before the API and workers start; if it fails, they don't
start and the database stays at the last migration that succeeded. Pin a version with
`SCROLLBACK_IMAGE=ghcr.io/yadavnarun/scrollback:X.Y.Z` (GPU: `:X.Y.Z-cuda`) to upgrade on your own schedule.
Migrations only go forward: to roll back, restore the pre-upgrade dump into a fresh database and start the older
image. More in [upgrading.md](upgrading.md).

## Workers

Raise `REEL_WORKERS` in `.env` for more saves in parallel (RAM permitting) and `docker compose up -d worker`. Don't
use `docker compose up --scale worker=N`: each worker container requeues interrupted jobs when it starts, which assumes
it's the only one. A worker that crashes is restarted within seconds and its save is picked up again.

## Demo data

To try the app with the fictional demo library, use a separate project so it gets its own empty database:

```bash
docker compose -p scrollback-demo up -d
docker compose -p scrollback-demo exec api scrollback seed-demo
docker compose -p scrollback-demo exec api scrollback token
```

(`seed-demo` refuses to touch a database that already has items. Use different `APP_PORT`s if both stacks run.)

To look around inside your own install instead, choose **Explore with a sample library** in the welcome steps (or
Settings › Your library). The items go into your personal vault, each marked *Sample*, and **Remove sample library**
in Settings takes them out again without touching your own saves.

## Troubleshooting

```bash
docker compose ps                        # health of every service
docker compose logs -f worker            # what the pipeline is doing
docker compose exec api python -m app.config show   # every setting and where it comes from
```

- **A save fails at "Transcribing" right after you changed the engine:** the item's error detail names the reason
  (e.g. `mlx-whisper` can't run in Docker). Set `engine: auto`.
- **Out of memory / a worker keeps restarting:** lower `REEL_WORKERS`, or use a smaller Whisper `model`.
- **The worker is "unhealthy" right after the first start:** it downloads models first; the health check allows 10
  minutes.
- **YouTube downloads fail:** yt-dlp needs updating more often than Scrollback releases; a newer image usually fixes
  it.
