#!/usr/bin/env bash
# Pi Motion Cam - Linux installer for Ubuntu / Debian / Raspberry Pi OS (works on a PC, a server or a Pi).
#
#   ./tools/install_linux.sh                 # venv + OpenCV 4 + ONNX Runtime + web dashboard service (port 8080)
#   ./tools/install_linux.sh --camera-service   # also run the camera program (main.py) as a service (Pi camera, USB or network camera)
#   ./tools/install_linux.sh --no-service       # only the venv; run by hand
#
# Options: --port N (default 8080) | --skip-apt | --camera-service | --no-service | --dry-run
# Needs: sudo (apt + systemd), internet. Re-running is safe (idempotent). Uninstall: sudo systemctl disable --now pi-motion-cam-web pi-motion-cam;
#        sudo rm /etc/systemd/system/pi-motion-cam*.service; rm -rf venv
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=8080; APT=1; SVC=1; CAM=0; DRY=0
while [ $# -gt 0 ]; do case "$1" in
  --port) PORT="$2"; shift;; --skip-apt) APT=0;; --no-service) SVC=0;; --camera-service) CAM=1;; --dry-run) DRY=1;;
  -h|--help) sed -n 2,11p "$0"; exit 0;; *) echo "unknown option $1"; exit 2;; esac; shift; done
run() { echo "+ $*"; [ $DRY = 1 ] || "$@"; }
say() { echo; echo "== $*"; }

say "Checking the system"
[ -r /etc/os-release ] && . /etc/os-release || ID=unknown
case "${ID:-unknown}${ID_LIKE:+ $ID_LIKE}" in *debian*|*ubuntu*|*raspbian*) ;; *) echo "Warning: this script targets Debian/Ubuntu/Raspberry Pi OS (found: ${PRETTY_NAME:-unknown}). Continuing anyway; apt steps may fail." ;; esac
PI=0; grep -qi "raspberry" /proc/device-tree/model 2>/dev/null && PI=1
echo "OS: ${PRETTY_NAME:-unknown} | arch: $(uname -m) | Raspberry Pi: $([ $PI = 1 ] && echo yes || echo no) | user: $USER | dir: $PWD"
case "$(uname -m)" in x86_64|aarch64|arm64) ;; *) echo "A 64-bit system is needed: ONNX Runtime has no version for $(uname -m). On a Raspberry Pi install the 64-bit Raspberry Pi OS."; [ $DRY = 1 ] || exit 1;; esac
PYV=$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null || echo none)
echo "python3: $PYV"

if [ $APT = 1 ]; then
  say "Installing system packages (apt)"
  PKGS="python3 python3-venv python3-pip curl ca-certificates libglib2.0-0"
  [ $PI = 1 ] && [ $CAM = 1 ] && PKGS="$PKGS python3-picamera2 python3-opencv python3-numpy"
  MISSING=""; for p in $PKGS; do dpkg -s "$p" >/dev/null 2>&1 || MISSING="$MISSING $p"; done
  if [ -n "$MISSING" ]; then run sudo apt-get update; run sudo apt-get install -y $MISSING; else echo "all system packages already present"; fi
fi
python3 -c 'import venv, ensurepip' 2>/dev/null || { echo "python3-venv is missing: run without --skip-apt or: sudo apt install python3-venv"; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || { echo "Python 3.9+ required (found $PYV)"; exit 1; }

say "Creating the virtual environment (./venv) with OpenCV 4"
VENVOPT=""; REQ=requirements-linux.txt; [ $PI = 1 ] && [ $CAM = 1 ] && { VENVOPT="--system-site-packages"; REQ=requirements.txt; }   # Pi camera: picamera2, OpenCV and numpy come from apt and must match
[ -x venv/bin/python ] || run python3 -m venv $VENVOPT venv
run ./venv/bin/pip install --quiet --upgrade pip
run ./venv/bin/pip install --quiet -r $REQ
[ $DRY = 1 ] || ./venv/bin/python - <<'PY'
import cv2, numpy, flask, yaml, onnxruntime
v = cv2.__version__
assert v.startswith("4."), f"OpenCV {v}: need 4.x (OpenCV 5 breaks the detectors)"
print(f"OpenCV {v} | numpy {numpy.__version__} | ONNX Runtime {onnxruntime.__version__} | flask {flask.__version__} - OK")
PY

say "Folders and models"
run mkdir -p captures events summaries
for f in yolox_tiny yolox_nano movenet_lightning plate_det_384 plate_ocr_xs; do [ -s docs/models/$f.onnx ] || { echo "docs/models/$f.onnx is missing: run  git checkout docs/models"; exit 1; }; done; echo "models: docs/models (part of the repo)"
[ "$PORT" != 8080 ] && [ -f config.yaml ] && [ $DRY = 0 ] && ./venv/bin/python -c "
import re,sys
p='config.yaml'; s=open(p).read()
s2=re.sub(r'(?m)^(web:[^\n]*\n(?:[ \t]+.*\n)*?[ \t]+port:\s*)\d+', lambda m: m.group(1)+'$PORT', s)
if s2!=s: open(p,'w').write(s2); print('web.port set to $PORT in config.yaml')
"

say "Self-test"
run ./venv/bin/python -c "
import sys; sys.path.insert(0,'.')
import modules, numpy; from modules.nets import Nets; print('features:', ', '.join(modules.REGISTRY))
n = Nets(); n.detect(numpy.zeros((360, 640, 3), 'uint8')); print('detector OK:', n.detector, round(n.speed()), 'ms per picture')
import webui.server; print('dashboard code imports OK')"

if [ $SVC = 1 ]; then
  say "Installing systemd service(s)"
  command -v systemctl >/dev/null || { echo "systemd not found: skipping services. Run: ./venv/bin/python -m webui.server"; SVC=0; }
fi
if [ $SVC = 1 ]; then
  sed -e "s|__USER__|$USER|g" -e "s|__DIR__|$PWD|g" pi-motion-cam-web.service > pi-motion-cam-web.local.service
  run sudo cp pi-motion-cam-web.local.service /etc/systemd/system/pi-motion-cam-web.service
  UNITS="pi-motion-cam-web"
  if [ $CAM = 1 ]; then
    sed -e "s|__USER__|$USER|g" -e "s|__DIR__|$PWD|g" pi-motion-cam.service > pi-motion-cam.local.service
    run sudo cp pi-motion-cam.local.service /etc/systemd/system/pi-motion-cam.service
    UNITS="$UNITS pi-motion-cam"
    SC=$(command -v systemctl); JC=$(command -v journalctl)   # let the dashboard restart the camera service + read its logs, nothing else
    [ $DRY = 1 ] || printf '%s ALL=(root) NOPASSWD: %s start pi-motion-cam, %s stop pi-motion-cam, %s restart pi-motion-cam, %s -u pi-motion-cam *\n' "$USER" "$SC" "$SC" "$SC" "$JC" | sudo tee /etc/sudoers.d/pi-motion-cam >/dev/null
    [ $DRY = 1 ] || { sudo chmod 440 /etc/sudoers.d/pi-motion-cam; sudo visudo -cf /etc/sudoers.d/pi-motion-cam >/dev/null || sudo rm -f /etc/sudoers.d/pi-motion-cam; }
  fi
  run sudo systemctl daemon-reload
  run sudo systemctl enable $UNITS
  run sudo systemctl restart $UNITS
  sleep 2
  for u in $UNITS; do echo "$u: $(systemctl is-active $u 2>/dev/null || true)"; done
else
  echo "No service installed. Run by hand: ./venv/bin/python -m webui.server   (dashboard)   and   ./venv/bin/python main.py --source video.mp4 --out test_out"
fi
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo; echo "============================================================"
echo " Done. Dashboard: http://${IP:-localhost}:$PORT   (no password by default: set web.password in config.yaml if others share your network)"
echo " Switch on the features you need (farm, theft, work, plates) in the dashboard, page Features."
echo " Logs: journalctl -u pi-motion-cam-web -f   |   restart: sudo systemctl restart pi-motion-cam-web"
echo "============================================================"
