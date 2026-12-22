#!/usr/bin/env bash
# Create a dedicated Cloudflare tunnel for Scrollback and point HOSTNAME at it.
# Usage: deploy/create-tunnel.sh reels.example.com
# Needs a one-time `cloudflared tunnel login` (browser) first. Does not touch any other tunnel.
set -euo pipefail
HOSTNAME="${1:?usage: create-tunnel.sh <hostname, e.g. reels.example.com>}"
NAME="${TUNNEL_NAME:-scrollback}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="$(grep -E '^APP_PORT=' "$ROOT/backend/.env" 2>/dev/null | cut -d= -f2 || true)"; PORT="${PORT:-47613}"

[ -f "$HOME/.cloudflared/cert.pem" ] || { echo "Run 'cloudflared tunnel login' first."; exit 1; }

if ! cloudflared tunnel info "$NAME" >/dev/null 2>&1; then
  cloudflared tunnel create "$NAME"
fi
ID="$(cloudflared tunnel list --output json | python3 -c "import json,sys; print(next(t['id'] for t in json.load(sys.stdin) if t['name']=='$NAME'))")"
cloudflared tunnel route dns "$NAME" "$HOSTNAME"

cat > "$ROOT/deploy/cloudflared.yml" <<EOT
tunnel: $ID
# QUIC (UDP) keeps failing on many home and office networks, and every failure stalls requests from the phone.
protocol: http2
credentials-file: $HOME/.cloudflared/$ID.json
ingress:
  - hostname: $HOSTNAME
    service: http://127.0.0.1:$PORT
  - service: http_status:404
EOT
cloudflared tunnel --config "$ROOT/deploy/cloudflared.yml" ingress validate
echo "Tunnel '$NAME' ($ID) → https://$HOSTNAME → 127.0.0.1:$PORT"
echo "Restart deploy/run.sh to start it."
