#!/usr/bin/env bash
# Run the stream relay (relay/) on THIS machine (your Pi or PC) and expose it over HTTPS with a free Cloudflare quick
# tunnel, so the GitHub Pages web app can use it. Use this when the hosted relay can't open YouTube: YouTube often
# blocks cloud/datacenter IPs, but your home internet connection works.
#   ./tools/relay_tunnel.sh            -> prints https://<random>.trycloudflare.com
#   then open https://vibhvesh.github.io/pi-motion-cam/?relay=https://<random>.trycloudflare.com
# Needs: python3-venv, ffmpeg. Downloads cloudflared (one binary, no account needed) into tools/bin.
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-10000}"
[ -d relay/.venv ] || { python3 -m venv relay/.venv && relay/.venv/bin/pip install -q -r relay/requirements.txt; }
mkdir -p tools/bin
CF="$(command -v cloudflared || echo tools/bin/cloudflared)"
if [ ! -x "$CF" ]; then
  case "$(uname -m)" in aarch64|arm64) A=arm64;; armv7l) A=arm;; x86_64) A=amd64;; *) echo "unsupported arch"; exit 1;; esac
  curl -fsSL -o tools/bin/cloudflared "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$A"
  chmod +x tools/bin/cloudflared; CF=tools/bin/cloudflared
fi
(cd relay && PATH="$PWD/.venv/bin:$PATH" PORT=$PORT exec .venv/bin/python app.py) & RPID=$!
trap 'kill $RPID 2>/dev/null; exit 0' INT TERM EXIT
sleep 2
echo "Relay on http://127.0.0.1:$PORT — starting tunnel (look for the https://….trycloudflare.com line):"
"$CF" tunnel --no-autoupdate --url "http://127.0.0.1:$PORT"
