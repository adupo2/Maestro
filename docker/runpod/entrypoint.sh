#!/usr/bin/env bash
# Start Maestro from the persistent volume.
#
# The image's code (/opt/maestro) is copied over $MAESTRO_DATA_DIR on every
# start. Files that are not part of the image (models, LoRAs, outputs,
# settings, wgp_config.json, uploads, ...) are never touched, so they persist
# across restarts and image updates. Without a volume this still works; the
# data just lives on the container disk.
set -euo pipefail

DATA_DIR="${MAESTRO_DATA_DIR:-/workspace/maestro}"
mkdir -p "$DATA_DIR" "${HF_HOME:-/workspace/hf-cache}"

echo "[Maestro] Syncing application code to $DATA_DIR ..."
rsync -a /opt/maestro/ "$DATA_DIR/"

cd "$DATA_DIR/app"
echo "[Maestro] Starting on ${SERVER_NAME:-0.0.0.0}:${SERVER_PORT:-7860}"
exec python launch.py "$@"
