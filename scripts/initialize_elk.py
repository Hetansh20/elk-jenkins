#!/usr/bin/env python3

import base64
import json
import re
import ssl
import subprocess
import sys
import time

from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPSHandler, ProxyHandler


CA_FILE = "/data/elk/certs/ca/ca.crt"
EXPECTED_VERSION = "8.13.0"
RETENTION_DAYS = 30

POLICY_NAME = "elk-logs-policy"
TEMPLATE_NAME = "elk-logs-template"
ROLE_NAME = "elk_logstash_writer"

NEW_REPOSITORY = "elk_snapshots_new"
OLD_REPOSITORY = "elk_snapshots_original"
EXPECTED_SNAPSHOT = "pre-rebuild-20261207-084026"


def fail(message):
    raise RuntimeError(message)


def required(values, key):
    value = values.get(key)

    if value is None or not str(value).strip():
        fail(f"Missing required setting: {key}")

    return str(value)


# Resolve Compose configuration without printing secrets.
result = subprocess.run(
    [
        "docker", "compose",
        "--env-file", ".env",
        "-p", "elk-stack",
        "config", "--format", "json"
    ],
    capture_output=True,
    text=True,
    check=True
)

config = json.loads(result.stdout)

services = config["services"]

es_env = services["elasticsearch"]["environment"]
ls_env = services["logstash"]["environment"]
kb_env = services["kibana"]["environment"]

elastic_password = required(es_env, "ELASTIC_PASSWORD")

kibana_password = required(
    kb_env, "ELASTICSEARCH_PASSWORD"
)

logstash_username = required(
    ls_env, "LOGSTASH_INTERNAL_USERNAME"
)

logstash_password = required(
    ls_env, "LOGSTASH_INTERNAL_PASSWORD"
)

index_prefix = required(
    ls_env, "LOG_INDEX_PREFIX"
)

if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", index_prefix):
    fail("Invalid log index prefix")

if logstash_username in {
    "elastic",
    "kibana",
    "kibana_system",
    "logstash_system",
    "beats_system",
    "apm_system",
    "remote_monitoring_user"
}:
    fail("Logstash must use a dedicated non-system user")

ports = services["elasticsearch"].get("ports", [])

es_ports = [
    p for p in ports
    if int(p["target"]) == 9200
]

if len(es_ports) != 1:
    fail("Expected exactly one Elasticsearch HTTP port mapping")

port = es_ports[0]

if port.get("host_ip") != "127.0.0.1":
    fail("Elasticsearch must remain bound to localhost")

ES_URL = f"https://127.0.0.1:{port['published']}"

context = ssl.create_default_context(cafile=CA_FILE)

opener = build_opener(
    ProxyHandler({}),
    HTTPSHandler(context=context)
)


def api(method, path, payload=None, username="elastic",
        password=None, timeout=30):

    if password is None:
        password = elastic_password

    credentials = base64.b64encode(
        f"{username}:{password}".encode()
    ).decode()

    headers = {
        "Authorization": f"Basic {credentials}",
        "Accept": "application/json",
    }

    data = None

    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()

    request = Request(
        ES_URL + path,
        data=data,
        headers=headers,
        method=method
    )

    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read()
            return json.loads(body) if body else {}

    except HTTPError as error:
        # Do not print response bodies containing sensitive data.
        fail(f"{method} {path}: HTTP {error.code}")


def acknowledged(response, operation):
    if response.get("acknowledged") is not True:
        fail(f"{operation}: not acknowledged")

    print(f"PASS: {operation}")


def main():

    print("Waiting for authenticated Elasticsearch HTTPS...")

    deadline = time.monotonic() + 300

    while True:
        try:
            health = api(
                "GET",
                "/_cluster/health?wait_for_status=yellow&timeout=5s",
                timeout=10
            )

            if (
                health.get("status") in {"yellow", "green"}
                and health.get("timed_out") is False
            ):
                break

        except (RuntimeError, URLError, TimeoutError):
            pass

        if time.monotonic() >= deadline:
            fail("Elasticsearch readiness timeout")

        time.sleep(5)

    print("PASS: Elasticsearch is ready")

    info = api("GET", "/")

    if info["version"]["number"] != EXPECTED_VERSION:
        fail("Unexpected Elasticsearch version")

    print(f"PASS: Elasticsearch version {EXPECTED_VERSION}")

    # Kibana service account.
    api(
        "POST",
        "/_security/user/kibana_system/_password",
        {"password": kibana_password}
    )

    print("PASS: Kibana system password configured")

    # Restricted Logstash writer role.
    role = {
        "cluster": ["monitor"],
        "indices": [
            {
                "names": [f"{index_prefix}-*"],
                "privileges": [
                    "auto_configure",
                    "create_index",
                    "index"
                ]
            }
        ]
    }

    api("PUT", f"/_security/role/{ROLE_NAME}", role)

    print("PASS: Logstash writer role configured")

    user = {
        "password": logstash_password,
        "roles": [ROLE_NAME],
        "full_name": "ELK Logstash service account",
        "enabled": True
    }

    api(
        "PUT",
        "/_security/user/" + quote(logstash_username, safe=""),
        user
    )

    print("PASS: Logstash service account configured")

    identity = api(
        "GET",
        "/_security/_authenticate",
        username=logstash_username,
        password=logstash_password
    )

    if (
        identity.get("username") != logstash_username
        or ROLE_NAME not in identity.get("roles", [])
    ):
        fail("Logstash authentication verification failed")

    print("PASS: Logstash service authentication")

    # Daily indices: deletion-only ILM, without rollover.
    policy = {
        "policy": {
            "phases": {
                "hot": {
                    "actions": {}
                },
                "delete": {
                    "min_age": f"{RETENTION_DAYS}d",
                    "actions": {
                        "delete": {}
                    }
                }
            }
        }
    }

    acknowledged(
        api("PUT", f"/_ilm/policy/{POLICY_NAME}", policy),
        "30-day ILM policy"
    )

    properties = {
        "@timestamp": {"type": "date"},
        "timestamp": {"type": "keyword"},
        "environment": {"type": "keyword"},
        "product": {"type": "keyword"},
        "service": {"type": "keyword"},
        "level": {"type": "keyword"},
        "severity": {"type": "integer"},
        "message": {
            "type": "text",
            "fields": {
                "keyword": {
                    "type": "keyword",
                    "ignore_above": 1024
                }
            }
        },
        "duration_ms": {"type": "float"},
        "status_code": {"type": "integer"},
        "extra": {"type": "flattened"},
        "parsed": {"type": "object", "enabled": False},
        "exception": {
            "type": "object",
            "properties": {
                "type": {"type": "keyword"},
                "message": {"type": "text"},
                "stacktrace": {"type": "text"}
            }
        },
        "geoip": {
            "properties": {
                "location": {"type": "geo_point"}
            }
        }
    }

    for field in [
        "trace_id", "span_id", "request_id",
        "user_id", "session_id", "logger",
        "module", "function"
    ]:
        properties[field] = {"type": "keyword"}

    template = {
        "index_patterns": [f"{index_prefix}-*"],
        "priority": 500,
        "template": {
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 0,
                "index.lifecycle.name": POLICY_NAME,
                "refresh_interval": "5s"
            },
            "mappings": {
                "properties": properties
            }
        }
    }

    acknowledged(
        api("PUT", f"/_index_template/{TEMPLATE_NAME}", template),
        "Application log index template"
    )

    # Writable repository for future snapshots.
    acknowledged(
        api(
            "PUT",
            f"/_snapshot/{NEW_REPOSITORY}",
            {
                "type": "fs",
                "settings": {
                    "location": "/usr/share/elasticsearch/snapshots",
                    "compress": True
                }
            }
        ),
        "New snapshot repository"
    )

    # Preserve the original repository as read-only.
    acknowledged(
        api(
            "PUT",
            f"/_snapshot/{OLD_REPOSITORY}?verify=false",
            {
                "type": "fs",
                "settings": {
                    "location":
                        "/usr/share/elasticsearch/snapshots-original",
                    "readonly": True
                }
            }
        ),
        "Original read-only snapshot repository"
    )

    repository_check = api(
        "POST",
        f"/_snapshot/{NEW_REPOSITORY}/_verify"
    )

    if not repository_check.get("nodes"):
        fail("Writable snapshot repository verification failed")

    print("PASS: Writable snapshot repository verified")

    snapshot = api(
        "GET",
        f"/_snapshot/{OLD_REPOSITORY}/{EXPECTED_SNAPSHOT}"
    )

    snapshots = snapshot.get("snapshots", [])

    if len(snapshots) != 1:
        fail("Expected original snapshot was not found")

    if snapshots[0].get("state") != "SUCCESS":
        fail("Original snapshot state is not SUCCESS")

    print("PASS: Original snapshot metadata")
    print("PASS: Original snapshot state SUCCESS")

    print("ELK initialization completed successfully")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(
            f"Initialization failed: {error}",
            file=sys.stderr
        )
        sys.exit(1)
