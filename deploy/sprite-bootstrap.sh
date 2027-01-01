#!/usr/bin/env bash
# Runs INSIDE a Sprite. Installs Bixel and registers it as the Sprite's http service.
#   BIXEL_REPO=https://github.com/<you>/bixel bash sprite-bootstrap.sh
set -euo pipefail
REPO="${BIXEL_REPO:-https://github.com/ahmardchain/bixel}"
APP=/home/sprite/bixel
if [ -d "$APP/.git" ]; then git -C "$APP" pull --ff-only; else git clone --depth 1 "$REPO" "$APP"; fi
cd "$APP"
python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt
mkdir -p /home/sprite/bixel-data
touch /home/sprite/bixel.env
chmod +x deploy/run.sh
# The web app: the child's page and the parent's page on the Sprite's URL.
# Per fly.io/sprites/agent-ready: one service owns the Sprite's HTTP port (8080 by default).
sprite-env services create web --cmd "$APP/deploy/run.sh" --args serve --http-port 8080 || \
  sprite-env services restart web || \
  echo "service create failed; start it by hand with: $APP/deploy/run.sh serve"
echo "Bixel installed in $APP"
