#!/bin/sh
# Scrollback installer for Docker (Linux, Windows with WSL 2, or a Mac).
#
#   curl -fsSL https://raw.githubusercontent.com/yadavnarun/scrollback/main/install.sh | sh
#
# It puts docker-compose.yml and .env in ~/scrollback (or the current folder, if it's a Scrollback checkout), asks
# which AI to use, starts the stack and prints your access code. Run it again to update; your .env is kept.
#
# Without prompts:  SCROLLBACK_AI=openai OPENAI_API_KEY=sk-... sh install.sh
#   SCROLLBACK_AI       openai | anthropic | gemini | ollama | skip
#   SCROLLBACK_DIR      where to install (default ~/scrollback)
#   SCROLLBACK_NO_START 1 = write the files but don't start anything
set -eu
umask 077   # .env holds API keys

RAW="${SCROLLBACK_RAW:-https://raw.githubusercontent.com/yadavnarun/scrollback/main}"

say()  { printf '%s\n' "$*"; }
bold() { printf '\033[1m%s\033[0m\n' "$*"; }
die()  { printf '\033[31mError:\033[0m %s\n' "$*" >&2; exit 1; }

fetch() {  # fetch URL FILE (gives up on a stalled connection instead of hanging, and retries)
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --connect-timeout 15 --max-time 120 --retry 3 --retry-delay 2 "$1" -o "$2" \
      || die "Couldn't download $1. Check your connection and run the installer again."
  elif command -v wget >/dev/null 2>&1; then
    wget -q --timeout=30 --tries=3 -O "$2" "$1" || die "Couldn't download $1. Check your connection and run the installer again."
  else die "curl or wget is needed to download files."; fi
}

# set_env KEY VALUE: replace the first `KEY=` or `# KEY=` line in .env, or append it.
set_env() {
  K="$1" V="$2" awk '
    BEGIN { k = ENVIRON["K"]; v = ENVIRON["V"]; done = 0 }
    !done && ($0 ~ "^" k "=" || $0 ~ "^# *" k "=") { print k "=" v; done = 1; next }
    { print }
    END { if (!done) print k "=" v }
  ' .env > .env.tmp && mv .env.tmp .env
}

get_env() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -n 1; }

# Prompts read from the terminal, since stdin is this script when it's piped from curl.
INTERACTIVE=0
if [ -z "${SCROLLBACK_AI:-}" ] && (exec </dev/tty) 2>/dev/null; then INTERACTIVE=1; fi

ask() {  # ask PROMPT -> $REPLY
  printf '%s' "$1" > /dev/tty
  read -r REPLY < /dev/tty || REPLY=""
}

ask_secret() {  # ask_secret PROMPT -> $REPLY, without echoing
  printf '%s' "$1" > /dev/tty
  stty -echo < /dev/tty 2>/dev/null || true
  read -r REPLY < /dev/tty || REPLY=""
  stty echo < /dev/tty 2>/dev/null || true
  printf '\n' > /dev/tty
}

# ---- 1. Docker ---------------------------------------------------------------------------------------------------
command -v docker >/dev/null 2>&1 || die "Docker isn't installed. Get it from https://docs.docker.com/get-docker/ and run this again."
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 isn't available (\`docker compose version\` failed). Update Docker and run this again."
if ! docker info >/dev/null 2>&1; then
  die "Docker isn't running, or your user can't use it. Start Docker Desktop, or on Linux add yourself to the docker group (sudo usermod -aG docker \$USER, then log in again)."
fi

# ---- 2. Files ----------------------------------------------------------------------------------------------------
if [ -z "${SCROLLBACK_DIR:-}" ] && [ -f docker-compose.yml ] && grep -q 'yadavnarun/scrollback' docker-compose.yml; then
  DIR=$(pwd)
  say "Using the Scrollback checkout in $DIR"
else
  DIR="${SCROLLBACK_DIR:-$HOME/scrollback}"
  mkdir -p "$DIR"
  cd "$DIR"
  say "Installing to $DIR"
  fetch "$RAW/docker-compose.yml" docker-compose.yml
  fetch "$RAW/docker-compose.gpu.yml" docker-compose.gpu.yml
  fetch "$RAW/.env.example" .env.example
fi
cd "$DIR"

NEW_ENV=0
if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  NEW_ENV=1
fi

# ---- 3. Settings (first install only) ------------------------------------------------------------------------------
if [ "$NEW_ENV" = 1 ]; then
  tz=""
  if [ -n "${TZ:-}" ]; then tz="$TZ"
  elif [ -r /etc/timezone ]; then tz=$(cat /etc/timezone)
  elif [ -L /etc/localtime ]; then tz=$(readlink /etc/localtime | sed 's|.*zoneinfo/||')
  fi
  [ -n "$tz" ] && set_env TZ "$tz"

  ai="${SCROLLBACK_AI:-}"
  if [ -z "$ai" ] && [ "$INTERACTIVE" = 1 ]; then
    bold ""
    bold "Which AI should Scrollback use?"
    say "  1) OpenAI (API key)"
    say "  2) Anthropic Claude (API key)"
    say "  3) Google Gemini (API key)"
    say "  4) Ollama on this machine (free, local)"
    say "  5) Skip for now (set it later in $DIR/.env)"
    ask "Choose 1-5 [1]: "
    case "$REPLY" in 2) ai=anthropic ;; 3) ai=gemini ;; 4) ai=ollama ;; 5) ai=skip ;; *) ai=openai ;; esac
  fi
  [ -z "$ai" ] && ai=skip

  key_for() {  # key_for VAR LABEL: take $VAR from the environment, or ask for it
    eval "val=\${$1:-}"
    if [ -z "$val" ] && [ "$INTERACTIVE" = 1 ]; then ask_secret "Paste your $2 API key (input hidden): "; val="$REPLY"; fi
    if [ -n "$val" ]; then set_env "$1" "$val"; else say "No key given: add $1 to $DIR/.env later."; fi
  }

  case "$ai" in
    openai)
      set_env AI_MODEL openai/gpt-4.1-mini
      key_for OPENAI_API_KEY OpenAI ;;
    anthropic)
      set_env AI_MODEL anthropic/claude-haiku-4-5
      set_env AI_MODEL_PIPELINE anthropic/claude-sonnet-4-5
      key_for ANTHROPIC_API_KEY Anthropic ;;
    gemini)
      set_env AI_MODEL gemini/gemini-2.5-flash
      key_for GEMINI_API_KEY Gemini ;;
    ollama)
      set_env AI_MODEL ollama/llama3.1
      set_env AI_MODEL_PIPELINE ollama/qwen2.5vl
      set_env AI_API_BASE http://host.docker.internal:11434
      say "Ollama: run \`ollama pull llama3.1 && ollama pull qwen2.5vl\`, and start Ollama with OLLAMA_HOST=0.0.0.0 so containers can reach it." ;;
    skip) ;;
    *) die "SCROLLBACK_AI must be openai, anthropic, gemini, ollama or skip (got: $ai)." ;;
  esac
else
  say "Keeping your existing .env"
fi

if [ "${SCROLLBACK_NO_START:-0}" = 1 ]; then
  say "Files are ready in $DIR. Start with: cd $DIR && docker compose up -d"
  exit 0
fi

# ---- 4. Start ----------------------------------------------------------------------------------------------------
bold ""
bold "Downloading and starting Scrollback…"
say "The image is about 6 GB: around 10 minutes on a fast connection the first time, longer on a slow one."
docker compose pull --quiet 2>/dev/null || say "Couldn't pull the image; Compose will build it locally instead (10-30 minutes)."
docker compose up -d

port=$(get_env APP_PORT); port="${port:-47613}"
url="http://localhost:$port"
printf 'Waiting for the app to come up'
i=0
until { command -v curl >/dev/null 2>&1 && curl -fsS "$url/api/health" >/dev/null 2>&1; } ||
      { command -v wget >/dev/null 2>&1 && wget -qO /dev/null "$url/api/health" 2>/dev/null; }; do
  i=$((i + 1))
  if [ "$i" -gt 90 ]; then
    printf '\n'
    die "It didn't start within 3 minutes. See what went wrong with: cd $DIR && docker compose logs api"
  fi
  printf '.'; sleep 2
done
printf '\n'

token=$(docker compose exec -T api scrollback token 2>/dev/null | tail -n 1 || true)

bold ""
bold "Scrollback is running."
say "  Open:         $url"
if [ -n "$token" ]; then say "  Access code:  $token"; else say "  Access code:  cd $DIR && docker compose exec api scrollback token"; fi
say ""
say "  It now downloads its models in the background: about 3 GB more, once (often 10-20 minutes)."
say "  The app shows the progress. Saves made meanwhile wait for the models, then finish by themselves."
say "  Want a look around first? Pick \"Explore with a sample library\" when you sign in."
say "  Instagram reels need a cookies.txt: https://github.com/yadavnarun/scrollback#instagram-downloads-cookies"
say "  Phone sharing needs HTTPS: https://github.com/yadavnarun/scrollback/blob/main/docs/self-hosting.md#https-for-your-phone"
say "  Settings live in $DIR/.env (run \`docker compose up -d\` after editing)."
