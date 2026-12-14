#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

umask 077

if [[ "${1:-}" == "--apply-inherited-lock" || "${1:-}" == "--check-inherited-lock" ]]; then
    test /proc/self/fd/9 -ef .deploy.lock
    flock -n 9

    if [ "$1" = "--apply-inherited-lock" ]; then
        set -- --apply
    else
        set --
    fi
else
    exec 9>".deploy.lock"

    flock -n 9 || {
        echo "ERROR: Another deployment or recovery is running."
        exit 1
    }
fi

BASELINE="d161aa3c0d47b351a0c7f73e1677ee059be3d36e"

FILES=(
    docker-compose.yml
    elasticsearch/config/elasticsearch.yml
    logstash/config/logstash.yml
    logstash/pipeline/logstash.conf
    kibana/config/kibana.yml
    filebeat/filebeat.yml
)

for FILE in "${FILES[@]}"; do
    git cat-file -e "$BASELINE:$FILE"

    if ! git show "$BASELINE:$FILE" | cmp -s - "$FILE"; then
        echo "ERROR: Configuration differs from baseline: $FILE"
        echo "Manual configuration restoration required."
        exit 1
    fi
done

echo "ROLLBACK CONFIGURATION INTEGRITY: PASS"

compose() {
    docker compose --env-file .env -p elk-stack "$@"
}

compose config --quiet

while IFS= read -r IMAGE; do
    docker image inspect "$IMAGE" >/dev/null
done < <(compose config --images)

while read -r SERVICE EXPECTED; do
    IMAGE=$(compose config --format json | python3 -c '
import json
import sys
config = json.load(sys.stdin)
print(config["services"][sys.argv[1]]["image"])
' "$SERVICE")
    ACTUAL=$(docker image inspect "$IMAGE" --format '{{.Id}}')

    if [ "$ACTUAL" != "$EXPECTED" ]; then
        echo "ERROR: Image identity mismatch for $SERVICE"
        exit 1
    fi

    echo "$SERVICE: VERIFIED IMAGE"
done < scripts/rollback-images.txt

echo "ROLLBACK IMAGE INTEGRITY: PASS"
echo "ROLLBACK PREFLIGHT: PASS"

if [ "${1:-}" != "--apply" ]; then
    echo "Validation only. No containers modified."
    exit 0
fi

echo "========== CONTROLLED RECOVERY =========="

wait_healthy() {
    local SERVICE="$1"
    local STATUS

    for attempt in $(seq 1 60); do
        STATUS=$(docker inspect "elk_$SERVICE"             --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}')

        if [ "$STATUS" = "healthy" ]; then
            echo "$SERVICE: HEALTHY"
            return 0
        fi

        sleep 5
    done

    echo "ERROR: $SERVICE recovery failed"
    return 1
}

for SERVICE in elasticsearch logstash kibana filebeat; do
    compose up -d --no-deps --pull never "$SERVICE"
    wait_healthy "$SERVICE"
done

docker exec elk_filebeat filebeat test output

python3 scripts/verify_ingestion.py

echo "RECOVERY EXECUTION: PASS"
