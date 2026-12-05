# Changelog

## [0.2.0](https://github.com/yadavnarun/scrollback/compare/v0.1.0...v0.2.0) (2026-12-05)


### Features

* **config:** scrollback.yaml + Settings › Pipeline & AI — step registry with plugins, per-source skips, Jinja prompt templates with overrides, JSON Schema, hot reload ([4451438](https://github.com/yadavnarun/scrollback/commit/4451438bb8f8527a79f1b4248561fd111d69da35))
* **deploy:** run anywhere — faster-whisper/API transcription engines, device selection, Docker images (cpu/cuda) and compose stack, Linux CI, GHCR release ([7b6d60b](https://github.com/yadavnarun/scrollback/commit/7b6d60b93810b007a09f58b6923e233b9d2b9250))
* **documents:** PDFs, Office, EPUB, text and audio via markitdown/pdfminer/pypdf; GitHub/GitLab/Gitea, arXiv, Wikipedia and Google Docs host strategies; long-document map-reduce with page citations; optional Playwright rendering; document/audio kinds in app and extension ([ba35ed0](https://github.com/yadavnarun/scrollback/commit/ba35ed0c289220cff3980af331c4fc092d956266))
* **vaults:** add new migration, routers and tests ([322dcd1](https://github.com/yadavnarun/scrollback/commit/322dcd1a3c9f87412cb90e919e96d7fd9d35f382))
* **vaults:** library switcher, multi-vault save, vault pages, invites/join, account devices + tokens, vault-scoped Ask; extension tokens + vault picker ([50ba632](https://github.com/yadavnarun/scrollback/commit/50ba632906adec53064d8973c0e1a6ea22468264))
* **vaults:** members and shared vaults — invites, device sessions, personal tokens, vault roles, visibility on every route, vault-scoped Ask/search/digests/syntheses, per-user recall/notes/profile, migration 0021 ([917cb6a](https://github.com/yadavnarun/scrollback/commit/917cb6a48d16413f442164b000fb0b5cd71e4395))


### Bug Fixes

* deterministic newest-first ordering (id tiebreak) for topic syntheses, profile and creator analysis; de-flake test ([5a62afe](https://github.com/yadavnarun/scrollback/commit/5a62afeec2634ad5afd8db2bf6c2c0efa884fce8))
* **fetch:** retry with an honest bot identity when a site refuses browser-like fetchers (Anubis-style bot walls, e.g. Codeberg) ([63f4a56](https://github.com/yadavnarun/scrollback/commit/63f4a56799bdfd5cd85bd1b629750692ac2d6095))
