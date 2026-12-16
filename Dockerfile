# syntax=docker/dockerfile:1.7
#
# Scrollback, self-hosted. Two images from one Dockerfile:
#
#   cpu   (default)  linux/amd64 + linux/arm64. CPU-only PyTorch; Whisper runs with faster-whisper (int8).
#   cuda             linux/amd64, NVIDIA GPU. PyTorch cu126, whose pip wheels also bring the CUDA 12 cuBLAS and
#                    cuDNN 9 libraries that faster-whisper's CTranslate2 needs (no separate CUDA base image).
#
#   docker build -t scrollback .                      # cpu
#   docker build --target cuda -t scrollback:cuda .   # cuda
#
# Each image is a dependency image (deps-cpu / deps-cuda: system packages, Python, the virtualenv, ~GBs) plus one
# small layer with Scrollback's own code, added with COPY --link. Releases build the dependency image only when
# deploy/docker/deps-key.sh changes, and pass it in as CPU_DEPS / CUDA_DEPS; a local build uses the stages below.
#
# The same image runs the API (`api`, the default), the workers (`worker`) and migrations (`migrate`); see
# docker-compose.yml and docs/self-hosting.md. The AI provider CLIs (claude, codex, …) aren't in the image: use the
# `api` provider (API keys or Ollama) — docs/self-hosting.md#ai-providers.

ARG PYTHON_VERSION=3.12
ARG UV_VERSION=0.11.6
ARG DENO_VERSION=2.9.8
ARG CPU_IMAGE=debian:bookworm-slim
# A published dependency image (ghcr.io/<owner>/scrollback:deps-<key>-…) or, by default, the stage built here
ARG CPU_DEPS=deps-cpu
ARG CUDA_DEPS=deps-cuda

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv
# yt-dlp solves YouTube's JavaScript challenges with Deno
FROM denoland/deno:bin-${DENO_VERSION} AS deno

# ---- the web app ----------------------------------------------------------------------------------------------
FROM --platform=$BUILDPLATFORM node:20-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- Python and the backend's dependencies (one virtualenv per PyTorch flavour) -------------------------------
FROM ${CPU_IMAGE} AS python
# A C toolchain and CA certificates for the few dependencies without a wheel for this platform (on linux/arm64,
# demucs's `sphn` builds from source with Rust, which maturin fetches by itself, against libopus; the runtime gets
# libopus0 with ffmpeg). Build stage only.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates build-essential pkg-config libopus-dev \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_PREFERENCE=only-managed UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
ARG PYTHON_VERSION
RUN uv python install ${PYTHON_VERSION}
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./

FROM python AS venv-cpu
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project --extra cpu

FROM python AS venv-cuda
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project --extra cuda

# ---- dependency images: everything but Scrollback's own code ------------------------------------------------
FROM ${CPU_IMAGE} AS deps-base
COPY deploy/docker/setup-runtime.sh /tmp/setup-runtime.sh
RUN sh /tmp/setup-runtime.sh && rm /tmp/setup-runtime.sh
COPY --from=python /opt/python /opt/python
COPY --from=deno /deno /usr/local/bin/deno
ENV PATH=/opt/venv/bin:$PATH PYTHONPATH=/app/backend PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data MODELS_DIR=/models SCROLLBACK_CONFIG=/config/scrollback.yaml \
    MODEL_CACHE_DIR=/models/fastembed HF_HOME=/models/huggingface TORCH_HOME=/models/torch \
    EASYOCR_MODULE_PATH=/models/easyocr XDG_CACHE_HOME=/models/cache HOME=/home/app \
    BACKUPS=external
WORKDIR /app/backend
VOLUME ["/data", "/models"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
ENTRYPOINT ["tini", "--", "scrollback"]
CMD ["api"]

FROM deps-base AS deps-cpu
COPY --from=venv-cpu /opt/venv /opt/venv

FROM deps-base AS deps-cuda
COPY --from=venv-cuda /opt/venv /opt/venv
# The NVIDIA libraries come as pip wheels with PyTorch (site-packages/nvidia/*/lib): make them findable for
# CTranslate2 (faster-whisper), which loads cuBLAS and cuDNN by name. The driver comes from the host at run time.
RUN ls -d /opt/venv/lib/python*/site-packages/nvidia/*/lib > /etc/ld.so.conf.d/nvidia-pip.conf && ldconfig
ENV NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility

# Loads the CUDA libraries CTranslate2 needs, without a GPU: release.yml builds it to check a new deps-cuda.
FROM deps-cuda AS deps-cuda-check
RUN python -c "import ctypes; [ctypes.CDLL(n) for n in ('libcublas.so.12', 'libcublasLt.so.12', 'libcudnn.so.9')]; import ctranslate2, torch; assert torch.version.cuda.startswith('12'), torch.version.cuda; print('cuda libs ok', torch.version.cuda, ctranslate2.__version__)"

# ---- Scrollback's own code: one small layer ------------------------------------------------------------------
FROM scratch AS app
COPY --chmod=755 deploy/docker/entrypoint.sh /usr/local/bin/scrollback
COPY --from=frontend /src/frontend/dist /app/frontend/dist
COPY backend/ /app/backend/
COPY version.txt LICENSE /app/

# ---- the images ----------------------------------------------------------------------------------------------
# --link keeps the app layer independent of the one below it: a release adds it to a published dependency image
# without rebuilding or even pulling that image.
FROM ${CUDA_DEPS} AS cuda
COPY --link --from=app / /

# cpu is the default target: keep it last
FROM ${CPU_DEPS} AS cpu
COPY --link --from=app / /
