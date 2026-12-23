#!/usr/bin/env bash
# Pi Motion Cam installer for a Raspberry Pi with a camera: dashboard + camera program, both start with the Pi.
# Same as  tools/install_linux.sh --camera-service . Options: --port N | --no-service | --skip-apt | --dry-run
set -e
cd "$(dirname "$0")"
ARGS=()
for a in "$@"; do case "$a" in --face|--dnn|--pose|--ocr|--alpr|--all) echo "Note: $a is not needed any more, all models are in the repo.";; *) ARGS+=("$a");; esac; done
exec bash tools/install_linux.sh --camera-service "${ARGS[@]}"
