#!/usr/bin/env bash
# Pi Motion Cam - Linux installer for Ubuntu / Debian / Raspberry Pi OS (works on a PC, a server or a Pi).
#
#   ./tools/install_linux.sh                 # venv + OpenCV 4 + dependencies + MobileNet-SSD model + web dashboard service (port 8080)
#   ./tools/install_linux.sh --camera-service   # also run the camera pipeline (main.py) as a service (needs a camera / Pi)
#   ./tools/install_linux.sh --no-service       # only the venv; run by hand
#
# Options: --port N (default 8080) | --no-dnn (skip the 23 MB MobileNet-SSD model) | --skip-apt | --camera-service | --no-service | --dry-run
# Needs: sudo (apt + systemd), internet. Re-running is safe (idempotent). Uninstall: sudo systemctl disable --now pi-motion-cam-web pi-motion-cam;
#        sudo rm /etc/systemd/system/pi-motion-cam*.service; rm -rf venv
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=8080; DNN=1; APT=1; SVC=1; CAM=0; DRY=0
while [ $# -gt 0 ]; do case "$1" in
  --port) PORT="$2"; shift;; --no-dnn) DNN=0;; --skip-apt) APT=0;; --no-service) SVC=0;; --camera-service) CAM=1;; --dry-run) DRY=1;;
  -h|--help) sed -n 2,11p "$0"; exit 0;; *) echo "unknown option $1"; exit 2;; esac; shift; done
run() { echo "+ $*"; [ $DRY = 1 ] || "$@"; }
say() { echo; echo "== $*"; }

say "Checking the system"
[ -r /etc/os-release ] && . /etc/os-release || ID=unknown
case "${ID:-unknown}${ID_LIKE:+ $ID_LIKE}" in *debian*|*ubuntu*|*raspbian*) ;; *) echo "Warning: this script targets Debian/Ubuntu/Raspberry Pi OS (found: ${PRETTY_NAME:-unknown}). Continuing anyway; apt steps may fail." ;; esac
PI=0; grep -qi "raspberry" /proc/device-tree/model 2>/dev/null && PI=1
echo "OS: ${PRETTY_NAME:-unknown} | arch: $(uname -m) | Raspberry Pi: $([ $PI = 1 ] && echo yes || echo no) | user: $USER | dir: $PWD"
PYV=$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null || echo none)
echo "python3: $PYV"

if [ $APT = 1 ]; then
  say "Installing system packages (apt)"
  PKGS="python3 python3-venv python3-pip curl ca-certificates libglib2.0-0"
  [ $PI = 1 ] && [ $CAM = 1 ] && PKGS="$PKGS python3-picamera2"
  MISSING=""; for p in $PKGS; do dpkg -s "$p" >/dev/null 2>&1 || MISSING="$MISSING $p"; done
  if [ -n "$MISSING" ]; then run sudo apt-get update; run sudo apt-get install -y $MISSING; else echo "all system packages already present"; fi
fi
python3 -c 'import venv, ensurepip' 2>/dev/null || { echo "python3-venv is missing: run without --skip-apt or: sudo apt install python3-venv"; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || { echo "Python 3.9+ required (found $PYV)"; exit 1; }

say "Creating the virtual environment (./venv) with OpenCV 4"
VENVOPT=""; [ $PI = 1 ] && [ $CAM = 1 ] && VENVOPT="--system-site-packages"   # picamera2 comes from apt on a Pi
[ -x venv/bin/python ] || run python3 -m venv $VENVOPT venv
run ./venv/bin/pip install --quiet --upgrade pip
run ./venv/bin/pip install --quiet -r requirements-linux.txt
[ $DRY = 1 ] || ./venv/bin/python - <<'PY'
import cv2, numpy, flask, yaml
v = cv2.__version__
assert v.startswith("4."), f"OpenCV {v}: need 4.x (OpenCV 5 breaks the detectors)"
print(f"OpenCV {v} | numpy {numpy.__version__} | flask {flask.__version__} - OK")
PY

say "Folders and model"
run mkdir -p captures known_faces unknown_faces events summaries attendance models plates
if [ $DNN = 1 ]; then
  B=https://raw.githubusercontent.com/djmv/MobilNet_SSD_opencv/master
  for f in MobileNetSSD_deploy.caffemodel MobileNetSSD_deploy.prototxt; do [ -s "models/$f" ] || run curl -fsSL -o "models/$f" "$B/$f"; done
  echo "MobileNet-SSD ready (set detector.type: mobilenet_ssd in config.yaml for people + animals + vehicles; HOG = people only)"
fi
[ "$PORT" != 8080 ] && [ -f config.yaml ] && [ $DRY = 0 ] && ./venv/bin/python -c "
import re,sys
p='config.yaml'; s=open(p).read()
s2=re.sub(r'(?m)^(web:[^\n]*\n(?:[ \t]+.*\n)*?[ \t]+port:\s*)\d+', lambda m: m.group(1)+'$PORT', s)
if s2!=s: open(p,'w').write(s2); print('web.port set to $PORT in config.yaml')
"

say "Self-test"
run ./venv/bin/python -c "
import sys; sys.path.insert(0,'.')
import modules; print('modules:', ', '.join(modules.REGISTRY))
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
echo " Packages: put  preset: farm_monitor  in config.yaml to switch on the farm bundle."
echo " Logs: journalctl -u pi-motion-cam-web -f   |   restart: sudo systemctl restart pi-motion-cam-web"
echo "============================================================"
