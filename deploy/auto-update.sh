#!/usr/bin/env bash
# Runs every 10 minutes from cron. Deploys new commits on GitHub main — but only after GitHub's
# automatic tests (CI) for that commit have passed. Logs to /var/log/vantage-update.log.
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
# Owner, 14 Dec 2026: GitHub builds the images and deploys them over SSH (deploy.yml) within minutes of CI passing, so this
# server does not build (its memory is too small for the frontend build). Building here is only the fallback when GitHub's
# deploy has not arrived an hour after the commit.
AGE=$(( $(date +%s) - $(git show -s --format=%ct "$NEW") ))
if [ "$AGE" -lt 3600 ]; then
  echo "$(date -u +%FT%TZ) waiting: GitHub builds and deploys ${NEW:0:7} (deploy.yml); local build only if it has not arrived in 60 min"; exit 0
fi
echo "$(date -u +%FT%TZ) deploying ${NEW:0:7} with a local build (GitHub's deploy did not arrive)"
git pull --ff-only -q
docker compose up -d --build --remove-orphans
docker image prune -f >/dev/null
git rev-parse HEAD > .deployed_commit
echo "$(date -u +%FT%TZ) deployed ${NEW:0:7}"
