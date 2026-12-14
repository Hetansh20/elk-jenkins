#!/usr/bin/env bash

set -Eeuo pipefail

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

if [ "${1:-}" != "--deploy" ]; then
    echo "Validation only. No containers modified."
    exit 0
fi

EXPECTED_COMMIT="${2:-}"

if [ -z "$EXPECTED_COMMIT" ]; then
    echo "ERROR: Expected commit hash is required."
    exit 1
fi

ACTUAL_COMMIT=$(git rev-parse HEAD)

if [ "$ACTUAL_COMMIT" != "$EXPECTED_COMMIT" ]; then
    echo "ERROR: Deployment commit mismatch."
    exit 1
fi

echo "Deployment commit verified: $ACTUAL_COMMIT"

echo "========== DEPLOYMENT =========="

test -z "$(git status --porcelain)"

echo "========== DEPLOYMENT SAFETY GATE =========="

bash scripts/rollback.sh --check-inherited-lock

echo "DEPLOYMENT SAFETY GATE: PASS"

recover_on_failure() {
    local RC="$1"

    trap - ERR

    echo "DEPLOYMENT FAILED: Exit code $RC"
    echo "Attempting restricted service recovery..."

    # Preserve the deployment lock during recovery.
    if bash scripts/rollback.sh --apply-inherited-lock; then
        echo "SERVICE RECOVERY: PASS"
    else
        echo "SERVICE RECOVERY: FAILED"
        echo "Manual intervention required."
    fi

    exit "$RC"
}

trap 'recover_on_failure "$?"' ERR

compose up -d --no-deps --pull never elasticsearch

wait_healthy() {
    local container="$1"

    for attempt in $(seq 1 60)
    do
        STATUS=$(docker inspect "$container"           --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}')

        if [ "$STATUS" = "healthy" ]; then
            echo "$container: HEALTHY"
            return 0
        fi

        sleep 5
    done

    echo "$container: HEALTH CHECK FAILED"
    return 1
}

wait_healthy elk_elasticsearch

compose up -d --no-deps --pull never logstash

wait_healthy elk_logstash

compose up -d --no-deps --pull never kibana

wait_healthy elk_kibana

compose up -d --no-deps --pull never filebeat

wait_healthy elk_filebeat

docker exec elk_filebeat filebeat test output

echo "========== FUNCTIONAL VERIFICATION =========="

python3 - <<'VERIFY'
import runpy

api = runpy.run_path(
    "scripts/initialize_elk.py",
    run_name="elk_verification"
)["api"]

health = api("GET", "/_cluster/health")

assert health["status"] == "green"
assert health["unassigned_shards"] == 0

print("Elasticsearch cluster: PASS")

policy = api("GET", "/_ilm/policy/elk-logs-policy")
retention = policy["elk-logs-policy"]["policy"]["phases"]["delete"]["min_age"]

assert retention == "30d"

print("30-day log retention: PASS")
print("Indexed documents:", api("GET", "/logs-*/_count")["count"])
VERIFY

echo "========== END-TO-END INGESTION =========="

python3 scripts/verify_ingestion.py

echo "DEPLOYMENT: PASS"
