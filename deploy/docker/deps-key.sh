#!/bin/sh
# Prints a short hash of everything that goes into the dependency images (deps-cpu, deps-cuda in the Dockerfile):
# the Dockerfile, the runtime packages and the locked Python dependencies, but not Scrollback's own version, which
# release-please bumps every release without changing a single dependency. Releases reuse the dependency image
# tagged with this hash (ghcr.io/<owner>/scrollback:deps-<hash>-…), so they only add the app's own small layer, and
# an upgrade downloads megabytes instead of gigabytes.
set -eu
cd "$(dirname "$0")/../.."
{
  cat Dockerfile deploy/docker/setup-runtime.sh
  sed '/^version = /d' backend/pyproject.toml
  # uv.lock repeats the project's version under its own [[package]] entry
  awk 'skip && /^version = / { skip = 0; next } { skip = ($0 == "name = \"scrollback\"") } { print }' backend/uv.lock
} | { if command -v sha256sum >/dev/null 2>&1; then sha256sum; else shasum -a 256; fi; } | cut -c1-12
