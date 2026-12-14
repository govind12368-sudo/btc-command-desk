#!/usr/bin/env bash
# Runs every 10 minutes from cron. Deploys new commits on GitHub main — but only after GitHub's automatic tests (CI) for that
# commit have passed. Logs to /var/log/vantage-update.log.
# Owner, 14 Dec 2026: CI also builds the two Docker images and publishes them (release "images-latest"); this script downloads
# that file and deploy/update.sh loads and starts it, so this server no longer builds (its 1.87 GB cannot build the frontend
# without swapping). Building here is only the fallback when the built images have not appeared an hour after the commit.
set -euo pipefail
cd "$(dirname "$0")/.."
git fetch -q origin main
NEW="$(git rev-parse origin/main)"
[ "$(git rev-parse HEAD)" = "$NEW" ] && exit 0
REPO="$(git remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##; s#^[^@]*@##')"
RUNS="$(curl -fsS -m 20 "https://api.github.com/repos/${REPO}/commits/${NEW}/check-runs" || true)"
if [ -z "$RUNS" ] || ! echo "$RUNS" | grep -q '"conclusion": *"success"' || echo "$RUNS" | grep -qE '"conclusion": *("failure"|"cancelled"|"timed_out")|"status": *"(queued|in_progress)"'; then
  echo "$(date -u +%FT%TZ) waiting: CI for ${NEW:0:7} not passed yet"; exit 0
fi
# Never restart the site while the straddle bot is trading: 16:45-17:40 IST = 11:15-12:10 UTC.
HM=$((10#$(date -u +%H) * 60 + 10#$(date -u +%M)))
if [ "$HM" -ge 675 ] && [ "$HM" -lt 730 ]; then
  echo "$(date -u +%FT%TZ) waiting: straddle trade window (16:45-17:40 IST), ${NEW:0:7} deploys after it"; exit 0
fi
REL="https://github.com/${REPO}/releases/download/images-latest"
META="$(curl -fsSL -m 30 "$REL/images-latest.json" || true)"
BSHA="$(printf '%s' "$META" | sed -n 's/.*"sha": *"\([0-9a-f]*\)".*/\1/p')"
BSUM="$(printf '%s' "$META" | sed -n 's/.*"sha256": *"\([0-9a-f]*\)".*/\1/p')"
BUNDLE=/tmp/vantage-images.tar.gz
if [ "$BSHA" = "$NEW" ] && [ -n "$BSUM" ]; then
  echo "$(date -u +%FT%TZ) downloading the images built by GitHub for ${NEW:0:7}"
  curl -fsSL -m 900 -o "$BUNDLE" "$REL/vantage-images.tar.gz"
  if [ "$(sha256sum "$BUNDLE" | cut -d' ' -f1)" != "$BSUM" ]; then
    echo "$(date -u +%FT%TZ) download did not match its checksum; trying again next time"; rm -f "$BUNDLE"; exit 0
  fi
  echo "$(date -u +%FT%TZ) deploying ${NEW:0:7} from the built images"
  bash deploy/update.sh "$BUNDLE"
  echo "$(date -u +%FT%TZ) deployed ${NEW:0:7}"
  exit 0
fi
AGE=$(( $(date +%s) - $(git show -s --format=%ct "$NEW") ))
if [ "$AGE" -lt 3600 ]; then
  echo "$(date -u +%FT%TZ) waiting: GitHub has not published the built images for ${NEW:0:7} yet (local build only after 60 min)"; exit 0
fi
echo "$(date -u +%FT%TZ) deploying ${NEW:0:7} with a local build (built images did not appear)"
bash deploy/update.sh
echo "$(date -u +%FT%TZ) deployed ${NEW:0:7}"
