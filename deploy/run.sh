#!/usr/bin/env bash
# Runs a Bixel command on the Sprite with its settings loaded.
# Settings hold connector base URLs and folder ids, never API keys.
set -euo pipefail
APP=/home/sprite/bixel
set -a; [ -f /home/sprite/bixel.env ] && . /home/sprite/bixel.env; set +a
export BIXEL_HOME="${BIXEL_HOME:-/home/sprite/bixel-data}"
cd "$APP"
exec "$APP/.venv/bin/python" -m bixel "$@"
