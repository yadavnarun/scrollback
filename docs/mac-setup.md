# Setup on a Mac

The native setup uses the Apple GPU for Whisper and the vision models, so it's faster than Docker on a Mac. It's also
the only setup that works with the AI CLIs (your Claude, ChatGPT or Google plan).

## What you need

- An Apple Silicon Mac with 16 GB of RAM. `run.sh` starts two pipeline workers (each peaks at about 5 GB, plus about
  2 GB for the API). On an 8 GB Mac, put `REEL_WORKERS=1` in `backend/.env`.
- About 25 GB of disk: dependencies, ~6 GB of models, and your library.
- Docker Desktop (for Postgres), [uv](https://docs.astral.sh/uv/), Node 20+ and ffmpeg.
- Deno (`brew install deno`). yt-dlp needs it for YouTube.
- cloudflared (`brew install cloudflared`), only if you want to reach it from your phone.
- One AI provider. The default is [Claude Code](https://claude.com/claude-code), signed in so `claude` works in your
  terminal. Others: [docs/providers.md](providers.md).

## Install

```bash
git clone https://github.com/yadavnarun/scrollback && cd scrollback
./deploy/run.sh            # first run creates backend/.env and prints your access code
```

Open http://localhost:47613 and sign in with the access code. It's also in `backend/.env` as `APP_TOKEN`.

`run.sh` writes a random `APP_TOKEN` and `SESSION_SECRET` to `backend/.env`. The app won't start without both, so set
them yourself if you write `.env` by hand.

When the workers start they download the models (Whisper, Demucs, OCR, embeddings, reranker), about 6 GB, in the
background; it often takes 10–20 minutes. Today shows the progress, and a save made meanwhile finishes by itself once
the models are in. Later saves start right away.

## Run it as a background service

It shows up as **scrollback** in System Settings › General › Login Items.

```bash
deploy/scrollback install     # start at login, restart if it stops
deploy/scrollback status      # API / worker / tunnel up?
deploy/scrollback logs        # follow data/logs/scrollback.log
deploy/scrollback restart     # after pulling new code
deploy/scrollback stop | start | uninstall
```

`deploy/run.sh` is what the service runs. Use it directly only for a foreground session (Ctrl-C stops it).

Upgrading (backup, rebuild, migrations, rollback): [docs/upgrading.md](upgrading.md).

## Reach it from your phone (Cloudflare Tunnel)

The app listens only on `127.0.0.1:47613` (change it with `APP_PORT` in `backend/.env`). Android needs an HTTPS
address to offer "Share to Scrollback", and a dedicated Cloudflare tunnel gives you one. It doesn't touch other
tunnels you run.

1. Sign in once: `cloudflared tunnel login` (opens the browser; pick your domain).
2. Create the tunnel and DNS record: `./deploy/create-tunnel.sh reels.yourdomain.com`
3. Restart: `deploy/scrollback restart`. The tunnel now starts with the app and restarts if it drops.
4. On your phone, open `https://reels.yourdomain.com` in **Chrome**, sign in, then ⋮ → **Install app**.
5. In Instagram, YouTube, X, Reddit, Chrome or Photos, tap **Share → Scrollback**.

The address is public, but every page and API call needs your access code. To change the code, delete the `APP_TOKEN`
line from `backend/.env` and re-run `run.sh`. Delete `SESSION_SECRET` too to sign out every device.

## Reddit (free app key)

Reddit blocks anonymous API reads, so Reddit posts need a free app key:

1. Go to https://www.reddit.com/prefs/apps → **create another app…** → **script**. Any name; redirect URI
   `http://localhost`.
2. Put the ID (under the app name) and secret in `backend/.env` (`.env` in Docker):
   ```
   REDDIT_CLIENT_ID=...
   REDDIT_CLIENT_SECRET=...
   ```
3. Restart: `deploy/scrollback restart` (or `docker compose up -d` in Docker).

## Backups

The database is backed up daily to `data/backups/reel-YYYY-MM-DD.sql.gz` and kept for 14 days. Media lives in
`data/reels/`. Include the whole `data/` folder in Time Machine.

To restore, stop Scrollback and replace the database:

```bash
deploy/scrollback stop
docker compose -f deploy/docker-compose.yml up -d db
docker compose -f deploy/docker-compose.yml exec -T db dropdb -U reel --force reel
docker compose -f deploy/docker-compose.yml exec -T db createdb -U reel reel
gunzip -c data/backups/reel-2026-12-02.sql.gz | docker compose -f deploy/docker-compose.yml exec -T db psql -q -U reel reel
deploy/scrollback start
```

Docker backups: [docs/self-hosting.md](self-hosting.md#backups).
