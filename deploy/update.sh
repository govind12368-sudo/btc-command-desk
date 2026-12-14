#!/usr/bin/env bash
# Pull the latest code and start it. Data in MongoDB is kept.
#   update.sh /tmp/vantage-images.tar.gz   images built by GitHub CI (auto-update.sh downloads them): load and start, no build on this server
#   update.sh                              the old way: build the images here (fresh installs, or when GitHub's bundle is absent)
# Owner, 14 Dec 2026: the server has 1.87 GB of memory and the frontend build needs more, so every build here pushed the site
# into swap; GitHub's build machine now compiles both images and sends them over, and this script only loads and starts them.
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
BUNDLE="${1:-}"
if [ -n "$BUNDLE" ] && [ -f "$BUNDLE" ]; then
  echo "loading images from $BUNDLE"
  gunzip -c "$BUNDLE" | docker load
  rm -f "$BUNDLE"
  docker compose up -d --no-build --remove-orphans
else
  docker compose up -d --build --remove-orphans
fi
docker image prune -f >/dev/null
git rev-parse HEAD > .deployed_commit
docker compose ps
