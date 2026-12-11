# Production Engineering Platform

A Python-based software factory for creating, testing, packaging and releasing microservices, with Kubernetes delivery and production monitoring.

**Python · FastAPI · Docker · Kubernetes · GitHub Actions · Argo CD · PostgreSQL · Prometheus**

[![Factory CI](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml)

[Quick start](#quick-start) · [Architecture](#architecture) · [Verified results](#verified-results) · [Source code](#engineering-details)

## What it does

- Generates FastAPI services with tests, Dockerfiles and service ownership metadata.
- Runs automated tests and security scans before publishing container images.
- Promotes immutable image digests through staging and production configurations.
- Defines Kubernetes canary rollouts with Prometheus-based health analysis.
- Registers services through an authenticated PostgreSQL-backed control plane.
- Automates browser checks and read-only incident triage.

Built as a local, self-hosted engineering reference for platform engineering, DevOps and SRE. No paid cloud infrastructure is required.

## Architecture

```mermaid
flowchart LR
    A[Service generator] --> B[CI: test and scan]
    B --> C[Container registry]
    C --> D[Staging]
    D --> E[Reviewed promotion]
    E --> F[Production canary]
    F --> G[Monitoring]
```

GitHub Actions builds and scans the reference service. Kubernetes and Kustomize define the target environments; Argo CD and Argo Rollouts provide the GitOps and progressive-delivery configurations. Envoy Gateway handles staging HTTP routing in the supplied manifests.

The local control plane runs independently of the reference workload:

```mermaid
flowchart LR
    A[Operator] --> B[FastAPI control plane]
    B --> C[Connection pool]
    C -->|Restricted runtime role| D[(PostgreSQL)]
    E[Alembic migration job] -->|Owner role| D
    F[Hourly cleanup] -->|Execute-only function| D
```

## Verified results

Both verification and image publishing passed in [CI run 48696432084](https://github.com/FarnazNK/production-engineering-platform/actions/runs/48696432084), commit `6121f7d`.

| Check | Result |
| --- | --- |
| Python test suite | 16 passed |
| PostgreSQL integration tests | 3 passed |
| Playwright browser journey | Passed |
| Reference container smoke tests | Passed |
| Trivy HIGH/CRITICAL vulnerability and secret gates | Passed for reference test and release images |
| Kubernetes manifest rendering | Passed for staging and production |
| Scanned image publication | Published to GHCR |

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

1. Review changes and run CI before publishing a scanned reference image.
2. Promote its immutable digest into staging with `python scripts/promote.py staging IMAGE@sha256:DIGEST`.
3. Verify staging and submit a separate production promotion using the same merged staging digest.
4. Reconcile through Argo CD; subsequent production rollouts use 20% and 50% replica-weighted canaries with candidate-specific Prometheus analysis.
5. Abort unhealthy rollouts and reconcile an approved recovery change in Git.

The first rollout establishes a baseline. Replace initial image digest placeholders and follow the [deployment guide](docs/deployment.md) before running a cluster lab. Manual CI verification does not publish release images.

Security controls include non-root runtime containers, restricted Kubernetes pod security, dropped capabilities, read-only filesystems, network policies, generated local credentials, parameterized SQL and separate database roles. The cleanup function has a fixed search path, restricted execution and bounded batch size. Reference image publishing is gated on Trivy results. See [SECURITY.md](SECURITY.md).

## Scope and next steps

This repository is a working engineering reference, not a live production service or a measured enterprise-scale deployment. CI verifies the reference workloads and renders Kubernetes manifests; live gateway integration, canary failure recovery, network-policy enforcement and disaster recovery still require cluster testing. Staging has Gateway API routing; precise production traffic-weighted canaries are not implemented.

Priorities are higher test coverage, independent control-plane image scanning, load benchmarks, production TLS and identity, stronger database provisioning controls, backup/restore exercises, and optional local-model agents. The current single operator token is not multi-tenant authorization. No paid cloud or hosted AI service is required; GitHub-hosted usage is subject to its allowances.

## Documentation

- [Kubernetes deployment](docs/deployment.md)
- [Gateway and load balancing](docs/gateway.md)
- [Database migrations and idempotency](docs/data.md)
- [Browser and production automation](docs/agents.md)
- [Operations and incident response](docs/operations.md)
- [Engineering roadmap](docs/roadmap.md)
