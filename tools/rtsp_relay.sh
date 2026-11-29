#!/usr/bin/env bash
# RTSP test stream: re-publish a public HLS (or YouTube) live cam as RTSP so you can test the exact RTSP path an
# IP camera uses, without owning one. (Public RTSP demo cameras are almost all dead/firewalled; this always works.)
#
#   ./tools/rtsp_relay.sh                       # Farm Sanctuary cow-barn YouTube live cam -> rtsp://<pi>:8554/farm
#   ./tools/rtsp_relay.sh <source-url> <name>   # any HLS/HTTP/YouTube URL -> rtsp://<pi>:8554/<name>
#   then: dashboard 🧪 Test -> 📡 Live stream test -> rtsp://127.0.0.1:8554/farm   (or main.py --source rtsp://...)
# Needs ffmpeg (sudo apt install -y ffmpeg). Downloads MediaMTX (single ~20 MB binary) into tools/bin on first run.
# YouTube direct URLs expire after ~6 h: just re-run the script. Ctrl+C stops both. Port 8554 is reachable from your LAN, so VLC on a phone/PC can open it too.
set -euo pipefail
cd "$(dirname "$0")"
SRC="${1:-https://www.youtube.com/watch?v=CvhjgMSzKWI}"
NAME="${2:-farm}"
VER="${MEDIAMTX_VERSION:-v1.21.4}"
mkdir -p bin
command -v ffmpeg >/dev/null || { echo "Install ffmpeg first: sudo apt install -y ffmpeg"; exit 1; }
MTX="$(command -v mediamtx || echo bin/mediamtx)"
if [ ! -x "$MTX" ]; then
  case "$(uname -m)" in aarch64|arm64) A=linux_arm64;; armv7l) A=linux_armv7;; x86_64) A=linux_amd64;; *) echo "unsupported arch"; exit 1;; esac
  echo "Downloading MediaMTX $VER ($A)…"
  curl -fsSL "https://github.com/bluenviron/mediamtx/releases/download/$VER/mediamtx_${VER}_${A}.tar.gz" | tar xz -C bin mediamtx
  MTX=bin/mediamtx
fi
if [[ "$SRC" =~ (youtube\.com|youtu\.be) ]]; then   # resolve YouTube to its direct HLS URL
  YTDLP="$(command -v yt-dlp || echo ../venv/bin/yt-dlp)"
  JS=(); command -v deno >/dev/null || ! command -v node >/dev/null || JS=(--js-runtimes node)
  YT="$SRC"; SRC=""
  for C in "" mweb web_safari; do   # mweb often still works when YouTube says "confirm you're not a bot"
    EA=(); [ -n "$C" ] && EA=(--extractor-args "youtube:player_client=$C")
    SRC="$("$YTDLP" "${JS[@]}" "${EA[@]}" -g -f 'bv*[height<=720]/b[height<=720]/b' "$YT" 2>/dev/null | head -1)" || true
    [ -n "$SRC" ] && break
  done
  [ -n "$SRC" ] || { echo "yt-dlp could not resolve $YT (update yt-dlp: ../venv/bin/pip install -U yt-dlp)"; exit 1; }
fi
cat > bin/mediamtx.yml <<YML
logLevel: warn
rtspAddress: :8554
rtmp: no
hls: no
webrtc: no
srt: no
paths:
  all_others:
YML
MTX="$(cd "$(dirname "$MTX")" && pwd)/$(basename "$MTX")"
(cd bin && exec "$MTX" mediamtx.yml) & MPID=$!   # run inside bin/ so its auto TLS cert files stay out of the repo
trap 'kill $MPID 2>/dev/null; kill $FPID 2>/dev/null; exit 0' INT TERM EXIT
sleep 1
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo "RTSP relay: rtsp://127.0.0.1:8554/$NAME  (LAN: rtsp://${IP:-<pi-ip>}:8554/$NAME)  <- $SRC"
while true; do   # re-start ffmpeg if the public source drops (DOT cams blip every ~20-30 min)
  ffmpeg -hide_banner -loglevel error -reconnect 1 -reconnect_streamed 1 -reconnect_on_network_error 1 -rw_timeout 30000000 -re -i "$SRC" -an -c:v copy -f rtsp -rtsp_transport tcp "rtsp://127.0.0.1:8554/$NAME" & FPID=$!
  wait $FPID || true
  echo "source dropped - reconnecting in 3 s"; sleep 3
done
