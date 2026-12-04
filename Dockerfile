# syntax=docker/dockerfile:1.7
#
# Scrollback, self-hosted. Two images from one Dockerfile:
#
#   cpu   (default)  linux/amd64 + linux/arm64. CPU-only PyTorch; Whisper runs with faster-whisper (int8).
#   cuda             linux/amd64, NVIDIA GPU. CUDA 12 + cuDNN 9 (what faster-whisper's CTranslate2 needs), PyTorch cu126.
#
#   docker build -t scrollback .                      # cpu
#   docker build --target cuda -t scrollback:cuda .   # cuda
#
# The same image runs the API (`api`, the default), the workers (`worker`) and migrations (`migrate`); see
# docker-compose.yml and docs/self-hosting.md. The AI provider CLIs (claude, codex, …) aren't in the image: use the
# `api` provider (API keys or Ollama) — docs/self-hosting.md#ai-providers.

ARG PYTHON_VERSION=3.12
ARG UV_VERSION=0.11.6
ARG DENO_VERSION=2.9.8
ARG CPU_IMAGE=debian:bookworm-slim
ARG CUDA_IMAGE=nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04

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

# ---- everything but the virtualenv, shared by both images ----------------------------------------------------
FROM scratch AS bundle
COPY --from=python /opt/python /opt/python
COPY --from=deno /deno /usr/local/bin/deno
COPY --chmod=755 deploy/docker/entrypoint.sh /usr/local/bin/scrollback
COPY --from=frontend /src/frontend/dist /app/frontend/dist
COPY backend/ /app/backend/
COPY version.txt LICENSE /app/

# ---- cuda -----------------------------------------------------------------------------------------------------
FROM ${CUDA_IMAGE} AS cuda
COPY deploy/docker/setup-runtime.sh /tmp/setup-runtime.sh
RUN sh /tmp/setup-runtime.sh && rm /tmp/setup-runtime.sh
COPY --from=bundle / /
COPY --from=venv-cuda /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PYTHONPATH=/app/backend PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data MODELS_DIR=/models SCROLLBACK_CONFIG=/config/scrollback.yaml \
    MODEL_CACHE_DIR=/models/fastembed HF_HOME=/models/huggingface TORCH_HOME=/models/torch \
    EASYOCR_MODULE_PATH=/models/easyocr XDG_CACHE_HOME=/models/cache HOME=/home/app \
    BACKUPS=external NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility
WORKDIR /app/backend
VOLUME ["/data", "/models"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
ENTRYPOINT ["tini", "--", "scrollback"]
CMD ["api"]

# ---- cpu (the default target: keep it last) -------------------------------------------------------------------
FROM ${CPU_IMAGE} AS cpu
COPY deploy/docker/setup-runtime.sh /tmp/setup-runtime.sh
RUN sh /tmp/setup-runtime.sh && rm /tmp/setup-runtime.sh
COPY --from=bundle / /
COPY --from=venv-cpu /opt/venv /opt/venv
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
