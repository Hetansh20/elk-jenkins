#!/usr/bin/env bash

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

umask 077

exec 9>"$PROJECT_DIR/.deploy.lock"

flock -n 9 || {
    echo "ERROR: Another deployment is running."
    exit 1
}

compose() {
    docker compose \
      --env-file .env \
      -p elk-stack "$@"
}

echo "========== ELK DEPLOYMENT PREFLIGHT =========="

test -f .env
test -f docker-compose.yml

docker info >/dev/null

compose config --quiet

echo "Compose configuration: PASS"

git diff --check

echo "Git diff check: PASS"

IMAGES=$(compose config --images)

test -n "$IMAGES"

while IFS= read -r IMAGE
do
    test -n "$IMAGE" || continue

    echo "Checking $IMAGE..."
    docker image inspect "$IMAGE" >/dev/null
done <<< "$IMAGES"

echo "Local images: PASS"

echo "========== CURRENT STACK =========="

compose ps

echo "DEPLOYMENT PREFLIGHT: PASS"
echo "Validation only. No containers modified."
