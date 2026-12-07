# ELK Stack with Jenkins CI/CD

Centralized logging for multiple applications, services and environments using Elasticsearch, Logstash, Kibana and Filebeat on an Azure Ubuntu virtual machine.

> **Status: planned rebuild.** This repository is being developed incrementally. Configuration files, deployment scripts and CI/CD automation described below are planned until committed and verified. Previous deployment success does not establish success of this rebuild.

## Architecture

```mermaid
flowchart LR
    A[Application JSON logs] --> B[Filebeat]
    B --> C[Logstash]
    C --> D[Elasticsearch]
    D --> E[Kibana]
    G[GitHub] --> J[Jenkins]
    J --> H[Validated deployment configuration]
    H -.-> B
    H -.-> C
    H -.-> D
    H -.-> E
    U[Authorized operator] --> T[SSH tunnel]
    T --> E
```

Filebeat harvests application logs, Logstash parses and enriches events, Elasticsearch indexes them, and Kibana provides search and visualization. Jenkins will automate validated deployments only after manual verification.

## Technology stack

| Component | Version / platform |
| --- | --- |
| Elasticsearch | 8.13.0 |
| Logstash | 8.13.0 |
| Kibana | 8.13.0 |
| Filebeat | 8.13.0 |
| Operating system | Ubuntu 24.04 LTS |
| Infrastructure | Azure VM |
| Container runtime | Docker Engine and Compose v2 |
| CI/CD | Jenkins and GitHub |

The pinned Elastic release is retained for compatibility with the existing deployment. Review security advisories and supported upgrade paths before production use.

## Deployment conventions

Use operator-provided values for the SSH host, user, deployment directory, Elasticsearch data directory, application log directory and backup location. Keep actual infrastructure inventory in private operational documentation. The intended Compose project is `elk-stack`; use one consistent project name and explicitly verify its resources before cleanup. Deploy individual services in sequence using Compose rather than starting the entire project at once. Actual service names must be confirmed against the committed Compose configuration.

## Planned repository structure

```text
elk-jenkins/
├── README.md
├── .gitignore
├── .env.example
├── docker-compose.yml
├── Jenkinsfile
├── deploy.sh
├── elasticsearch/config/elasticsearch.yml
├── logstash/config/logstash.yml
├── logstash/pipeline/logstash.conf
├── kibana/config/kibana.yml
├── filebeat/filebeat.yml
├── scripts/setup.sh
├── scripts/verify.sh
└── docs/
    ├── deployment.md
    ├── backup-recovery.md
    └── troubleshooting.md
```

Runtime data, credentials, backups and application logs must remain outside the repository and outside directories synchronized with `rsync --delete`.

## Deployment roadmap

| Phase | Scope | Acceptance criteria | Status |
| --- | --- | --- | --- |
| 1 | Inventory and scoped cleanup | Jenkins deployment paused; existing resources identified; writers stopped; application logs and persistent data retained; only confirmed disposable ELK resources removed | Pending verification |
| 2 | Elasticsearch backup/archive | Supported snapshot verified where feasible; any offline filesystem archive clearly labeled as not a supported Elasticsearch backup; sufficient space and recovery plan confirmed | Pending |
| 3 | Fresh configuration | Compose configuration valid; secrets protected; mounts, permissions, health checks and network reviewed | Pending |
| 4 | Elasticsearch | Authenticated API responds; cluster health meets single-node policy; storage mount verified | Pending |
| 5 | Initialization | Required service credentials, roles, index templates and lifecycle policies verified; initialization exits successfully | Pending |
| 6 | Logstash | Pipeline configuration passes validation; Beats listener reachable internally; persistent queue writable and retained across container recreation | Pending |
| 7 | Kibana | Status API reports ready; authorized user can sign in via SSH tunnel | Pending |
| 8 | Filebeat | Configuration and output tests pass; log mounts and persistent registry verified | Pending |
| 9 | End-to-end testing | Unique test event reaches expected Elasticsearch index and appears in Kibana | Pending |
| 10 | Networking and security | Internal connectivity, restricted bindings, authentication, TLS policy and SSH access reviewed | Pending |
| 11 | Jenkins CI/CD | Controlled deployment passes; repeated runs preserve data; failure and rollback procedures verified | Pending |

**Safety dependency:** before removing any data-bearing resource, take and verify a supported Elasticsearch snapshot if historical indices must be recoverable. This may require completing part of Phase 2 before Phase 1 cleanup. Do not remove unknown volumes, queues, registries or existing data directories. A cold copy of the Elasticsearch data directory is not a supported restore mechanism. No global Docker prune, volume prune or broad filesystem deletion is part of this procedure.

## Phase 1: read-only inventory

Run on the target VM. These commands do not remove resources:

```bash
hostname
cat /etc/os-release
docker --version
docker compose version
sudo docker ps -a --filter label=com.docker.compose.project=elk-stack
sudo docker volume ls --filter label=com.docker.compose.project=elk-stack
sudo docker network ls --filter label=com.docker.compose.project=elk-stack
sudo docker ps -a --filter ancestor=docker.elastic.co/elasticsearch/elasticsearch:8.13.0
df -h
```

Review container mounts, Git status, Jenkins job activity, backup capacity and any manually created containers before approving cleanup. Preserve uncommitted configuration changes and do not reset the deployment checkout blindly. Do not proceed to destructive commands until the inventory has been reviewed.

## Log organization

The intended layout beneath the configured application log root is:

```text
<log-root>/<environment>/<product>/<service>/app.log
```

Each line should contain one JSON object. Example:

```json
{"timestamp":"2026-01-01T12:00:00Z","level":"INFO","environment":"dev","product":"product-a","service":"api-service","message":"Service started","trace_id":"example-trace"}
```

The intended daily index naming convention is `logs-<environment>-<product>-<service>-YYYY.MM.dd`. Verify the actual routing and lifecycle policy during initialization and ingestion testing. Do not log credentials, access tokens or sensitive personal data.

## Storage and persistence

| Data | Requirement |
| --- | --- |
| Elasticsearch | Dedicated persistent storage; verified backup before destructive changes |
| Logstash | Dedicated persistent queue directory or volume; monitor capacity and permissions |
| Filebeat | Persistent registry to reduce unwanted rereads; document replay behavior |
| Application logs | Read-only mount into Filebeat; never delete during ELK cleanup |
| Credentials | Restricted runtime configuration or Jenkins credentials |

Plan for duplicate events during replay or at-least-once delivery. Persistent queues are not a replacement for backups.

## Networking and access

| Port | Service | Intended access |
| --- | --- | --- |
| 22 | SSH | Authorized operators only |
| 9200 | Elasticsearch HTTP API | Internal or loopback for administration |
| 9300 | Elasticsearch transport | Internal only |
| 5044 | Logstash Beats input | Internal or explicitly authorized sources |
| 9600 | Logstash monitoring API | Internal only |
| 5601 | Kibana | Loopback host binding with SSH forwarding |
| 5000 | Optional legacy ingestion | Disabled unless explicitly required |

Example from an operator workstation (replace placeholders):

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:15601:127.0.0.1:5601 SSH_USER@VM_HOST
```

Open `http://127.0.0.1:15601` if Kibana is configured for HTTP, or use HTTPS if configured. The SSH tunnel requires a working SSH connection and a reachable remote loopback listener. Keep Elasticsearch and Kibana off the public internet. Use least-privilege service credentials and verify TLS settings. Azure NSG changes require an authorized infrastructure administrator; do not weaken host security to bypass network restrictions.

## Jenkins CI/CD (planned)

The deployment pipeline should:

1. Check out an approved Git revision and validate configuration.
2. Run security and secret checks without printing credentials.
3. Prevent concurrent deployments and require approval for destructive operations.
4. Synchronize only managed configuration files; review `rsync --delete` exclusions and dry-run output.
5. Deploy services in dependency order and check readiness after each stage.
6. Run a unique end-to-end ingestion test and record the deployed revision.
7. Stop on failure and follow a documented recovery procedure.

SCM polling must remain disabled or gated during manual rebuild. Do not switch the existing Jenkins job to this repository until deployment files and validation gates are ready. Never commit `.env`, private keys, passwords, runtime logs or backup archives.

## Verification and troubleshooting

Use container status, service logs, authenticated health APIs, configuration tests and a uniquely identifiable ingestion event. A running container alone is not proof of service readiness. For network issues, distinguish container connectivity, host listening sockets, host firewall policy and Azure network controls. Do not assume direct public connectivity is required for a functioning pipeline.

Every phase requires review of actual command output before the next phase begins. Update documentation with verified results, not anticipated success.

## Reference implementation

The earlier implementation is available at [elk-ci-cd](https://github.com/Hetansh20/elk-ci-cd). It is a reference for migration, not proof that this repository is deployed or production-ready.
