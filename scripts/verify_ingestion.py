import json
import runpy
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

api = runpy.run_path(
    "scripts/initialize_elk.py",
    run_name="elk_verification"
)["api"]

trace_id = f"ci-canary-{uuid.uuid4().hex}"

log_file = Path(
    "/data/log/elk/test/elk-validation/ci-canary/validation.log"
)

event = {
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "level": "INFO",
    "message": "Jenkins automated ingestion verification",
    "trace_id": trace_id
}

with log_file.open("a") as f:
    f.write(json.dumps(event) + "\n")

print(f"Canary generated: {trace_id}", flush=True)

query = {
    "query": {
        "term": {
            "trace_id": trace_id
        }
    }
}

deadline = time.monotonic() + 180

while time.monotonic() < deadline:
    result = api("POST", "/logs-*/_count", query)
    count = result["count"]

    if count == 1:
        print("END-TO-END INGESTION: PASS")
        break

    if count > 1:
        raise SystemExit("FAIL: Duplicate canary events")

    time.sleep(5)
else:
    raise SystemExit("FAIL: Canary event not indexed within 180 seconds")
