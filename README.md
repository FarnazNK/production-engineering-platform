# Production Engineering Platform

A Python-based software factory for creating, testing, packaging and releasing microservices, with Kubernetes delivery and production monitoring.

**Python · FastAPI · Docker · Kubernetes · GitHub Actions · Argo CD · PostgreSQL · Prometheus**

[![Factory CI](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml)

[Quick start](#quick-start) · [Architecture](#architecture) · [Verified results](#verified-results) · [Source code](#engineering-details)

## What it does

- Generates FastAPI services with tests, Dockerfiles and service ownership metadata.
- Configures automated tests, reference/control-plane image security gates and digest-preserving reference image publication with keyless signatures and an SPDX SBOM.
- Promotes immutable image digests through staging and production configurations.
- Defines Kubernetes canary rollouts with Prometheus-based health analysis.
- Registers services through an authenticated PostgreSQL-backed control plane.
- Automates browser checks and read-only incident triage.

Built as a local, self-hosted engineering reference for platform engineering, DevOps and SRE. No paid cloud infrastructure is required.

## Architecture

The factory has three separate execution areas: **CI and release management**, **Kubernetes workload delivery**, and **a local service registry**. Git is the source of deployment configuration; GHCR stores container images. The local registry records service metadata and does not trigger builds or deployments.

### 1. Build and release control

```mermaid
flowchart TB
    DEV["Developer / reviewer"]
    CLI["Python CLI<br/>Generate FastAPI service"]
    GIT["GitHub repository<br/>Source code + deployment manifests"]
    CI["GitHub Actions<br/>Pytest · PostgreSQL tests · Playwright"]
    SCAN["Docker build + Trivy security gate"]
    REG["GHCR<br/>Immutable reference image"]
    PROM["Promotion script + reviewed PRs<br/>Staging first, same digest in production"]
    ARGO["Argo CD<br/>Manual sync"]
    K8S["Kubernetes<br/>Staging + production configurations"]
    DEV --> CLI
    CLI -->|"Commit generated files"| GIT
    GIT -->|"Push / PR"| CI
    CI --> SCAN
    SCAN -->|"Passing main build"| REG
    REG -->|"Published digest"| PROM
    DEV -->|"Review staging evidence"| PROM
    PROM -->|"Update Kustomize image digest"| GIT
    GIT -->|"Desired state"| ARGO
    ARGO -->|"Apply manifests"| K8S
    REG -->|"Kubelet pulls image"| K8S
```

CI builds the reference application, not every generated service automatically. The promotion script updates desired state in Git; it does not deploy or verify live health. See [release workflow](#release-and-security-model).

### 2. Kubernetes runtime and monitoring

```mermaid
flowchart TB
    USER["HTTP client"]
    INTERNAL["Internal production client"]
    OPS["Operator"]
    CD["Argo CD / manual sync"]
    subgraph STAGE["factory-staging namespace"]
        GW["Envoy Gateway HTTPRoute<br/>/api/v1 and /ui"]
        SS["ClusterIP Service :8080"]
        SD["FastAPI Deployment<br/>2 configured replicas"]
        GW --> SS --> SD
    end
    subgraph PROD["factory-production namespace"]
        PS["ClusterIP Service :8080"]
        ST["Stable FastAPI pods"]
        CA["Candidate FastAPI pods"]
        R["Argo Rollouts controller"]
        PS --> ST
        PS --> CA
        R -->|"Manage replica counts"| ST
        R -->|"20% then 50% canary"| CA
    end
    subgraph OBS["Monitoring / operator tools"]
        PM["Prometheus"]
        TR["Python triage CLI<br/>Read-only recommendations"]
    end
    USER --> GW
    INTERNAL --> PS
    CD --> SD
    CD --> R
    PM -->|"Scrape /metrics via PodMonitor"| ST
    PM -->|"Scrape /metrics via PodMonitor"| CA
    R -->|"Query candidate metrics"| PM
    TR -->|"Query via local port-forward"| PM
    TR -->|"Recommendations"| OPS
    OPS -->|"Review release / recovery"| CD
```

Both workload manifests configure a preStop drain marker and a 35-second termination grace period. Readiness returns 503 while the marker exists; liveness stays independent. Production analysis checks the candidate request count, error ratio and slow-request ratio. The configured thresholds are at least 20 requests in the measurement window, at most 1% errors and at most 5% slow requests. Canary weights control replicas, not exact traffic percentages. The gateway manifests are staging-only and applied separately. These are deployment configurations, not a live cluster diagram.

### 3. Local control plane and data security

```mermaid
flowchart TB
    CLIENT["Local operator<br/>Bearer token + Idempotency-Key"]
    subgraph COMPOSE["Docker Compose — private network"]
        API["FastAPI control plane<br/>Host loopback :8081"]
        POOL["psycopg pool<br/>1–8 connections"]
        MIG["Alembic + role provisioning<br/>One-time migration job"]
        CLEAN["Hourly cleanup worker"]
        FN["Bounded database function<br/>Execute-only permission"]
        subgraph DB["PostgreSQL :5432 — no published host port"]
            S[("services")]
            I[("idempotency_keys")]
        end
        API --> POOL
        POOL -->|"Runtime role: SELECT / INSERT"| S
        POOL -->|"Runtime role: SELECT / INSERT / UPDATE"| I
        MIG -->|"Owner: schema + grants"| DB
        CLEAN --> FN
        FN -->|"Delete expired keys only"| I
    end
    CLIENT -->|"POST /api/v1/services"| API
```

Registration and its idempotency response are committed atomically. The reference FastAPI workload is stateless and does not depend on this database. See [data lifecycle](docs/data.md).

For request sequences, failure behavior, trust boundaries and exact implementation links, see the [detailed architecture guide](docs/architecture.md).

## Verified results

Historical baseline (before the build-once and signing changes): both verification and image publishing passed in [CI run 48696432084](https://github.com/FarnazNK/production-engineering-platform/actions/runs/48696432084), commit `6121f7d`.

| Check | Result |
| --- | --- |
| Python test suite | 16 passed |
| PostgreSQL integration tests | 3 passed |
| Playwright browser journey | Passed |
| Reference container smoke tests | Passed |
| Trivy HIGH/CRITICAL vulnerability and secret gates | Passed for reference test and release images |
| Kubernetes manifest rendering | Passed for staging and production |
| Scanned image publication | Published to GHCR |

Phase 1 verification passed in [PR CI run 52452142307](https://github.com/FarnazNK/production-engineering-platform/actions/runs/52452142307): 16 Python tests passed (3 database tests skipped, 51% statement coverage), 3 PostgreSQL integration tests passed (25% coverage), Playwright, digest-based container smoke testing, both Trivy gates, SPDX SBOM generation and manifest rendering passed. Main-only artifact transfer, publication and signing are not verified by this PR run. The drain test and updated smoke checks require a subsequent passing run.

The separate Python suite skips the three database-dependent tests, which run in the PostgreSQL integration step. Statement coverage was 51% in the Python suite and 25% in the separate integration run; these are not combined figures. The push run did not execute the PR-only promotion check.

## Engineering details

| Area | Implementation and source |
| --- | --- |
| Service creation | [CLI generator](factory/cli.py), FastAPI scaffold, tests, catalog metadata |
| Reference service | [FastAPI application](factory/api.py), versioned endpoints, health checks and route/status metrics |
| Control plane | [Registration API](factory/control.py), bearer authentication, bounded connection pool, database-aware readiness |
| Data integrity | [Idempotency store](factory/idempotency.py), transactional deduplication, 24-hour expiration, concurrent request handling |
| Database security | [Role provisioning](factory/database_roles.py), [Alembic revisions](migrations/versions/), execute-only expiry cleanup |
| Testing | [Unit and integration tests](tests/), Playwright browser journey, container smoke tests |
| CI/CD | [GitHub Actions](.github/workflows/ci.yml), Trivy, digest-based [promotion](scripts/promote.py), PR promotion validation |
| Deployment | [Staging](deploy/staging/), [production](deploy/production/), [Argo CD](gitops/), [Envoy Gateway](deploy/gateway/) |
| Reliability | [Prometheus alerts and configuration](deploy/observability/), candidate-specific canary analysis, [read-only triage](agents/production.py) |
| Operations | [Runbooks](docs/operations.md), incident investigation and reviewed rollback procedures |

The control plane uses separate database owner, runtime and cleanup logins. The runtime pool holds one to eight connections with bounded waits and statement timeouts. Registration writes and stored idempotency responses commit in the same transaction. Replays return the original result; conflicting requests return HTTP 409 within the retention window. Hourly cleanup removes at most 1,000 expired records per execution using a restricted database function.

## Quick start

Requirements: Python 3.13 and Git; Docker Compose for the database-backed control plane.

```bash
git clone https://github.com/FarnazNK/production-engineering-platform.git
cd production-engineering-platform
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn factory.api:app --host 127.0.0.1 --port 8080
```

Open [API documentation](http://127.0.0.1:8080/docs) or the [reference interface](http://127.0.0.1:8080/ui).

```bash
curl --fail http://127.0.0.1:8080/readyz
curl --fail http://127.0.0.1:8080/api/v1/ping
curl --fail http://127.0.0.1:8080/metrics
```

### Generate a service

```bash
python -m factory.cli new-service orders-api --owner platform
cd services/orders-api
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The generator writes local files only. It does not create remote repositories or deploy workloads.

### Start the control plane

From the repository root, for a new local installation:

```bash
python scripts/local_secrets.py
docker compose up --build
```

The migration job provisions the restricted database roles before startup. The control plane listens on localhost:8081; PostgreSQL is not exposed on a host port. Service registration requires a bearer token and an `Idempotency-Key` header. See [data lifecycle](docs/data.md) for API configuration, existing-installation upgrades and integration tests.

### Run operational automation

With the reference API running on localhost:8080:

```bash
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m agents.browser
```

The browser journey captures desktop and mobile screenshots. With a local Prometheus port-forward configured, run `python -m agents.production` for read-only metrics triage. Both agents are deterministic Python automation, not LLM agents. See [agent configuration](docs/agents.md).

## Release and security model

1. Review changes and run CI. The reference image is built once, smoke-tested and scanned as an OCI artifact; the control-plane image has a separate scan gate. Main pushes transfer the verified artifact, preserve and compare its manifest digest, then sign and attest it.
2. [Verify the signature and SPDX attestation](docs/deployment.md#verify-a-release-before-promotion), then promote its immutable digest into staging with `python scripts/promote.py staging IMAGE@sha256:DIGEST`.
3. Verify staging and submit a separate production promotion using the same merged staging digest.
4. Reconcile through Argo CD; subsequent production rollouts use 20% and 50% replica-weighted canaries with candidate-specific Prometheus analysis.
5. Abort unhealthy rollouts and reconcile an approved recovery change in Git.

The first rollout establishes a baseline. Replace initial image digest placeholders and follow the [deployment guide](docs/deployment.md) before running a cluster lab. Manual CI verification does not publish release images.

Security controls include non-root runtime containers, restricted Kubernetes pod security, dropped capabilities, read-only filesystems, network policies, generated local credentials, parameterized SQL and separate database roles. The cleanup function has a fixed search path, restricted execution and bounded batch size. Reference image publishing is configured to require both image scan gates, matching OCI manifest digests, and Cosign signing and attestation verification for a successful release job. See [SECURITY.md](SECURITY.md).

## Scope and next steps

This repository is a working engineering reference, not a live production service or a measured enterprise-scale deployment. CI verifies the reference workloads and renders Kubernetes manifests; live drain timing and in-flight request behavior, gateway integration, canary failure recovery, network-policy enforcement and disaster recovery still require cluster testing. Staging has Gateway API routing; precise production traffic-weighted canaries are not implemented.

Priorities are verifying the new main-branch release gates, higher test coverage, load benchmarks, production TLS and identity, stronger database provisioning controls, backup/restore exercises, and optional local-model agents. The current single operator token is not multi-tenant authorization. No paid cloud or hosted AI service is required; GitHub-hosted usage is subject to its allowances.

## Documentation

- [Architecture and component interactions](docs/architecture.md)
- [Kubernetes deployment](docs/deployment.md)
- [Gateway and load balancing](docs/gateway.md)
- [Database migrations and idempotency](docs/data.md)
- [Browser and production automation](docs/agents.md)
- [Operations and incident response](docs/operations.md)
- [Engineering roadmap](docs/roadmap.md)
