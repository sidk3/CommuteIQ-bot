#!/bin/sh
# Run from a dedicated host checkout. Fast-forward the reviewed develop branch only.
set -eu
cd "$(dirname "$0")/.."
test "$(git branch --show-current)" = develop
git diff --quiet
git diff --cached --quiet
git pull --ff-only origin develop
docker compose -f compose.host.yaml config --quiet
docker compose -f compose.host.yaml build worker
docker compose -f compose.host.yaml exec -T worker python -m commute.backup
docker compose -f compose.host.yaml up -d
docker compose -f compose.host.yaml ps
