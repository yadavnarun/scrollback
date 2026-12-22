# Changelog

## [0.7.0](https://github.com/yadavnarun/scrollback/compare/v0.6.0...v0.7.0) (2026-12-22)


### Features

* read a post's comments: how people reacted, what draws them in, how it was made ([ecc4cfb](https://github.com/yadavnarun/scrollback/commit/ecc4cfb5e99fd958d4d8b768aa472b8411f55a9b))
* retry all failed saves in one tap; bulk re-runs wait behind new shares ([b410e1a](https://github.com/yadavnarun/scrollback/commit/b410e1a69f07f03e118ed70ec3e0746ab914ad35))
* **verify:** correct the notes the checker finds fault with, instead of only recording it ([d642060](https://github.com/yadavnarun/scrollback/commit/d6420600e9f4720fb42b9661c3a44a205e64c934))


### Bug Fixes

* **install:** don't hang forever on a stalled download ([f0f75e5](https://github.com/yadavnarun/scrollback/commit/f0f75e51c18d8fd057b721dc1f306b905f56a81a))
* **pipeline:** a save that hits the AI's usage limit resumes by itself when the limit lifts ([a688b19](https://github.com/yadavnarun/scrollback/commit/a688b19cf5e46b29b9380570ef7b5838c1e48b97))
* **pipeline:** keep the AI error code for usage limits (the app's rate-limit text is about sites) ([94fb3b9](https://github.com/yadavnarun/scrollback/commit/94fb3b9217e5a49148bfbdf419c4bb5bdd8fa527))
* **recall:** exact duplicate detection for re-sent grades, and other review findings ([2fa85d3](https://github.com/yadavnarun/scrollback/commit/2fa85d371520f836ff56d712f42ec0f803558bcf))
* **search:** stricter relevance floor, so off-topic queries stop returning a near-theme save ([1125ad9](https://github.com/yadavnarun/scrollback/commit/1125ad9e2bcefc4d9b4b77759eb0f73110b127dc))
* **tunnel:** use HTTP/2, not QUIC, so the phone stops stalling on failed UDP dials ([a187a59](https://github.com/yadavnarun/scrollback/commit/a187a59341e6ea2bf037c06eb08779a45bc39620))


### Performance

* **app:** saves on screen load before you tap them; thumbnails stay on the device ([bca67d7](https://github.com/yadavnarun/scrollback/commit/bca67d7a95102c2ae48c130b68e272ae841655df))
* **claude-cli:** send frames inline in one turn instead of one Read tool call each ([2981ce2](https://github.com/yadavnarun/scrollback/commit/2981ce278e0f52e6ceb4e33deedb2af1f8221dea))
* **search:** word matches at once, a leaner relevance check, and lists without a query per item ([459b06f](https://github.com/yadavnarun/scrollback/commit/459b06ff031478da2f5d403338f768e05efdf516))


### Documentation

* the image is about 5 GB, not 6 ([be38905](https://github.com/yadavnarun/scrollback/commit/be38905ff4370d0b56ec50f73c69c356d72c1b18))

## [0.6.0](https://github.com/yadavnarun/scrollback/compare/v0.5.0...v0.6.0) (2026-12-16)


### Features

* **sources:** save Bluesky posts (no account needed) ([87b75dd](https://github.com/yadavnarun/scrollback/commit/87b75dd50ae77cd3fbaa4ec305d544aab1ef2990)), closes [#3](https://github.com/yadavnarun/scrollback/issues/3)
* **sources:** save TikTok videos (no account needed) ([ed7b07a](https://github.com/yadavnarun/scrollback/commit/ed7b07a40ccc5ad1a569fb3a9a301d96dbfd3677)), closes [#2](https://github.com/yadavnarun/scrollback/issues/2)

## [0.5.0](https://github.com/yadavnarun/scrollback/compare/v0.4.0...v0.5.0) (2026-12-16)


### Features

* **ios:** a ready-made Shortcut instead of building one by hand ([328bd24](https://github.com/yadavnarun/scrollback/commit/328bd242734d87678215888590c4755f400662e1))
* **recall:** a daily streak, and answers that survive a closing page ([50d00a4](https://github.com/yadavnarun/scrollback/commit/50d00a4d9c9a90346441d72e1e15f4c000ff0fdb))
* **recall:** download your Recall cards for Anki ([47bf893](https://github.com/yadavnarun/scrollback/commit/47bf893170a3cc2e4651bcb685b54b8ea9bf89ad)), closes [#5](https://github.com/yadavnarun/scrollback/issues/5)
* **search:** int8 search models by default (1.1 GB instead of 4.5 GB); installs keep theirs ([ab2c4d7](https://github.com/yadavnarun/scrollback/commit/ab2c4d733a1733c59f93ad4c498e49c53dd752bc))
* **setup:** download the browser extension in one click, then paste an address and a key ([6d64ce9](https://github.com/yadavnarun/scrollback/commit/6d64ce957bab12d18a994fcdf6cbfa56395573c3))


### Bug Fixes

* **ios:** plainer Shortcut questions; say it asks twice the first time ([9049535](https://github.com/yadavnarun/scrollback/commit/9049535fcab9f79e896eed3704e493d56a7960bf))


### Documentation

* **readme:** the iPhone Shortcut is one tap now ([77108bc](https://github.com/yadavnarun/scrollback/commit/77108bcf98963c09ee339662ad1a88c89b87d84a))

## [0.4.0](https://github.com/yadavnarun/scrollback/compare/v0.3.0...v0.4.0) (2026-12-16)


### Features

* **app:** show the model download, offer the sample library and ready notifications ([bc7d752](https://github.com/yadavnarun/scrollback/commit/bc7d752e1d65149c076413de2d38f1aa10fd9753))
* **import:** bulk import from pastes, bookmarks, Pocket, Raindrop, Readwise, Instagram and YouTube exports ([709705f](https://github.com/yadavnarun/scrollback/commit/709705fcbbdb3529da173711954a847d83b1e04e))
* **import:** Import many page, progress with pause/cancel, quick-import banner and docs ([deebd38](https://github.com/yadavnarun/scrollback/commit/deebd389d5c1db61f1d1fb7d961f2087924686bf))
* **item:** show key-point and technique times without playable media ([fd59eac](https://github.com/yadavnarun/scrollback/commit/fd59eac03dc8032d367156a2a56a3cc871e86125))
* **models:** download models in the background when a worker starts, with progress ([1851306](https://github.com/yadavnarun/scrollback/commit/18513063add51dac963e31488dc9d9a2f2c487cb))
* **onboarding:** say plainly when phone sharing needs HTTPS ([5118369](https://github.com/yadavnarun/scrollback/commit/5118369bb3e7a0b01b6ef6532a6d69a16652977d))
* **sample:** a removable sample library in your own library ([40416d8](https://github.com/yadavnarun/scrollback/commit/40416d83cac5518624de74a9a236780e1362c880))
* **sample:** free stock photos for the sample library's thumbnails ([fb9e3af](https://github.com/yadavnarun/scrollback/commit/fb9e3af438bf66cf9ace5fdafa085216c1c560bc))
* **sample:** photo thumbnails, a creator swipe file, a podcast and a lived-in Recall ([b038153](https://github.com/yadavnarun/scrollback/commit/b0381530940c92a07422ef790c91b680aabe0046))
* share an item's notes and an Ask answer as plain text ([a55f317](https://github.com/yadavnarun/scrollback/commit/a55f3179ebcf1388b5da6b2671e1a6ce35f83d71))


### Bug Fixes

* **models:** don't reload EasyOCR/Demucs or flash progress on a restart ([c7986e0](https://github.com/yadavnarun/scrollback/commit/c7986e0b522247127c815130f8c48fa91f822eb6))
* **models:** warm up Demucs only where separate_vocals would use it ([c4463e8](https://github.com/yadavnarun/scrollback/commit/c4463e8e6c10740407e12f27c0b9f1ee3d829bf3))
* **today:** keep a card's time on one line next to the Sample tag ([5473d7e](https://github.com/yadavnarun/scrollback/commit/5473d7ed920973207ec6f14598ebc20193eabf1a))


### Performance

* **pipeline:** notes first, overlapped steps, leaner transcription and Deeper ([39a675e](https://github.com/yadavnarun/scrollback/commit/39a675e8a4997de71ae5d17fcca9db5638d8a507))


### Documentation

* **readme:** four short clips of what a save gives you ([b54d5c1](https://github.com/yadavnarun/scrollback/commit/b54d5c11566b90a87442115c43a703e58e777c47))
* **readme:** lead with what a save gives you back ([a76c579](https://github.com/yadavnarun/scrollback/commit/a76c579cf6a320e5d48a70a22ece2d80855b7a76))
* **readme:** re-record the demo clips at full size ([c453dd9](https://github.com/yadavnarun/scrollback/commit/c453dd9512b3935a798eea3f93b51fa5ca5fb937))
* say the model download happens in the background, with progress ([dbca43c](https://github.com/yadavnarun/scrollback/commit/dbca43c95515917f8d9fa0139b8c0ffcff2c4353))

## [0.3.0](https://github.com/yadavnarun/scrollback/compare/v0.2.0...v0.3.0) (2026-12-16)


### Features

* **install:** one-command Docker installer ([7028b76](https://github.com/yadavnarun/scrollback/commit/7028b76c2444d01dbfc227ad5f69c8a411b4e064))


### Bug Fixes

* **api:** clamp negative offset/limit instead of a database error ([0d80cab](https://github.com/yadavnarun/scrollback/commit/0d80cab8b3ced9525e782f896d633075183a47bc))
* **api:** member/vault edge cases that leaked or misrouted data ([d65b802](https://github.com/yadavnarun/scrollback/commit/d65b8025a0455d2ced16d2111e8b62613fa291d6))
* **deploy:** scripts no longer exit silently without backend/.env; PUID works with named volumes ([0c0fbde](https://github.com/yadavnarun/scrollback/commit/0c0fbde5b2b33ed7ac3cf5a79f0cfcc36d42ade5))
* **fetch:** stream linked images and post videos with a size cap ([e8d5432](https://github.com/yadavnarun/scrollback/commit/e8d5432a64ee054dde10ac682ee6ad16c29f5489))
* **members:** a vault invite dies when its maker stops owning the vault ([76437d4](https://github.com/yadavnarun/scrollback/commit/76437d4900fa9e5eca566a2cec0252c12001f961))
* **research:** only keep http(s) source links for Deeper notes ([06a137c](https://github.com/yadavnarun/scrollback/commit/06a137c763f1fdf457e7a95b844ed1aa3654aa93))


### Documentation

* cut the README to a quick read, move detail into docs/ ([1538601](https://github.com/yadavnarun/scrollback/commit/153860119b3b131ab8d8020317c44cff76a78cbf))

## [0.2.0](https://github.com/yadavnarun/scrollback/compare/v0.1.0...v0.2.0) (2026-12-16)


### Features

* bring saves back — never-opened items resurface on Today, the share screen offers the daily question or today's Recall, reminders lead with a real question ([e8da84d](https://github.com/yadavnarun/scrollback/commit/e8da84d4f026c5d14b743f36e5da299d3ae79d2c))
* **config:** scrollback.yaml + Settings › Pipeline & AI — step registry with plugins, per-source skips, Jinja prompt templates with overrides, JSON Schema, hot reload ([4451438](https://github.com/yadavnarun/scrollback/commit/4451438bb8f8527a79f1b4248561fd111d69da35))
* **deeper:** every save is a seed — research what it mentions on the web into cited, shared, expandable nodes ([acad07c](https://github.com/yadavnarun/scrollback/commit/acad07c417ee10fc9f230780f35f316056eb864a))
* **deploy:** run anywhere — faster-whisper/API transcription engines, device selection, Docker images (cpu/cuda) and compose stack, Linux CI, GHCR release ([7b6d60b](https://github.com/yadavnarun/scrollback/commit/7b6d60b93810b007a09f58b6923e233b9d2b9250))
* **documents:** PDFs, Office, EPUB, text and audio via markitdown/pdfminer/pypdf; GitHub/GitLab/Gitea, arXiv, Wikipedia and Google Docs host strategies; long-document map-reduce with page citations; optional Playwright rendering; document/audio kinds in app and extension ([ba35ed0](https://github.com/yadavnarun/scrollback/commit/ba35ed0c289220cff3980af331c4fc092d956266))
* **extension:** offline queue — saves land locally first and upload when Scrollback is reachable (alarms + backoff, popup list, auth/permanent error handling) ([e7270d8](https://github.com/yadavnarun/scrollback/commit/e7270d87a48e88c25cb1a1adb8c945940de8fc96))
* **graph:** knowledge graph — themes, typed connections, tag tidy-up, graph view, graph-aware Ask, Obsidian sync ([09f5c83](https://github.com/yadavnarun/scrollback/commit/09f5c83076afb60af8be5f925574f3cf8c31ced4))
* **vaults:** add new migration, routers and tests ([322dcd1](https://github.com/yadavnarun/scrollback/commit/322dcd1a3c9f87412cb90e919e96d7fd9d35f382))
* **vaults:** library switcher, multi-vault save, vault pages, invites/join, account devices + tokens, vault-scoped Ask; extension tokens + vault picker ([50ba632](https://github.com/yadavnarun/scrollback/commit/50ba632906adec53064d8973c0e1a6ea22468264))
* **vaults:** members and shared vaults — invites, device sessions, personal tokens, vault roles, visibility on every route, vault-scoped Ask/search/digests/syntheses, per-user recall/notes/profile, migration 0021 ([917cb6a](https://github.com/yadavnarun/scrollback/commit/917cb6a48d16413f442164b000fb0b5cd71e4395))


### Bug Fixes

* **demo:** make seed_demo.py work with members and vaults, runnable as documented ([7b02193](https://github.com/yadavnarun/scrollback/commit/7b021932138c5d7744bd269bb33064376f96debc))
* deterministic newest-first ordering (id tiebreak) for topic syntheses, profile and creator analysis; de-flake test ([5a62afe](https://github.com/yadavnarun/scrollback/commit/5a62afeec2634ad5afd8db2bf6c2c0efa884fce8))
* **fetch:** retry with an honest bot identity when a site refuses browser-like fetchers (Anubis-style bot walls, e.g. Codeberg) ([63f4a56](https://github.com/yadavnarun/scrollback/commit/63f4a56799bdfd5cd85bd1b629750692ac2d6095))
* **first-run:** honest AI status, setup errors that say what to fix, Docker-aware wording ([21d4c4d](https://github.com/yadavnarun/scrollback/commit/21d4c4d25cc1efd3afddb68ec3ed3504f02f2f4a))
* **instagram:** accept newer instagram.com/share/&lt;id&gt; links (no /reel/ segment) ([9b6c5f3](https://github.com/yadavnarun/scrollback/commit/9b6c5f378b724c8e2731d1c840b6c743b6a847a3))
* **onboarding:** clearer Add to Home Screen steps for Chrome/Edge/Firefox on iOS (scroll the actions list, Edit Actions…) ([7b12a3d](https://github.com/yadavnarun/scrollback/commit/7b12a3dc42d3db6c876f6ba6511e839fbc1fb7bc))
* **security:** refuse private addresses for saved links, require SESSION_SECRET, trust proxy headers only from local networks ([c0c2ca5](https://github.com/yadavnarun/scrollback/commit/c0c2ca565b79c934d44f5a9bccdbf3a4939c21cb))


### Documentation

* make the setup docs true for strangers, plus a demo GIF ([2f4d8f3](https://github.com/yadavnarun/scrollback/commit/2f4d8f3b9746aaa6dfce86857d4b04b8f34a2175))
