#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

BASELINE="elk-stable-baseline"

git cat-file -e "$BASELINE^{commit}"

FILES=(
    docker-compose.yml
    elasticsearch/config/elasticsearch.yml
    logstash/config/logstash.yml
    logstash/pipeline/logstash.conf
    kibana/config/kibana.yml
    filebeat/filebeat.yml
)

# Validate availability of all rollback files.
for FILE in "${FILES[@]}"
do
    git cat-file -e "$BASELINE:$FILE"
    echo "Rollback source verified: $FILE"
done

echo "ROLLBACK PREFLIGHT: PASS"

if [ "${1:-}" != "--apply" ]; then
    echo "Validation only. No files or containers modified."
    exit 0
fi

echo "ERROR: Rollback execution is not enabled yet."
exit 1
