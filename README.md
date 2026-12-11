# Production Engineering Platform

A Python-first software factory reference for creating services and moving them through automated testing, secure container builds, reviewed releases and production operations. It brings together microservice scaffolding, a small service-registry control plane, Kubernetes delivery patterns and operational automation.

This is a portfolio and engineering reference: it demonstrates patterns relevant to enterprise and distributed systems, but it is not a deployed enterprise platform and does not claim measured capacity for millions of users.

[![Factory CI](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml)

## Project intent

The goal is to make the service lifecycle reproducible: generate a local service, test and package it, scan an immutable artifact, promote that same artifact through reviewed environments, and use telemetry to inform operations. The reference workload is intentionally small so the platform engineering and delivery mechanisms remain visible.

The repository demonstrates distributed-systems practices such as stateless application replicas, bounded database connections, transactional idempotency, explicit service readiness, immutable artifact promotion, canary rollout analysis and observable request behavior. These are design and implementation examples, not evidence of production scale or availability.

**Automation boundary:** the included browser and production-triage agents are deterministic, not LLM-based. Browser automation is read-only, and production triage reads bounded Prometheus queries and returns recommendations without changing infrastructure. Autonomous or approval-gated remediation is future work.

## Architecture

```mermaid
flowchart TD
    A[Service generator] --> B[GitHub pull request]
    B --> C[Tests and security checks]
    C --> D[Immutable container image - GHCR]
    D --> E[Kubernetes staging]
    E --> F[Reviewed promotion]
    F --> G[Argo CD and Argo Rollouts]
    G --> H[Production workload]
    U[Browser and clients] --> V[Envoy Gateway - staging]
    V --> E
    P[Playwright browser automation] --> U
    H --> M[Prometheus]
    M --> T[Read-only production triage]
    T --> R[Operator incident response]
    O[Authenticated local operator] --> K[FastAPI control plane]
    K --> Q[Bounded connection pool - runtime role]
    Q --> S[PostgreSQL - service registry and idempotency]
    L[Alembic migrations - owner role] --> S
    X[Hourly cleanup - execute-only role] --> Y[Bounded expiry function]
    Y --> S
```

The reference workload and local control plane are separate services. Envoy Gateway manifests currently target staging; the production rollout configuration uses replica-weighted canaries rather than precise gateway traffic splitting.

## Implemented capabilities

| Engineering area | Implementation |
| --- | --- |
| Developer tooling | Python CLI, FastAPI service generator, tests, ownership metadata |
| Application API | FastAPI, OpenAPI, versioned endpoints, health and readiness probes |
| Control plane | Authenticated service registration, input validation, bounded PostgreSQL connection pool, dependency-aware readiness |
| Data lifecycle | PostgreSQL, versioned Alembic migrations, 24-hour transactional idempotency, concurrent request deduplication and hourly cleanup |
| Browser engineering | Playwright Chromium journey, desktop and mobile screenshots, restricted network access |
| CI/CD | GitHub Actions, dependency checks, Python tests, migration integration tests, container smoke tests |
| Supply chain | Trivy vulnerability scanning, non-root images, immutable digest promotion, Dependabot |
| Deployment | Kubernetes, Kustomize, Argo CD, Argo Rollouts, staging and production manifests |
| Networking | Envoy Gateway, Gateway API HTTP routing, Kubernetes Services, NetworkPolicy |
| Reliability | Route/status-labeled Prometheus counters and latency histograms, candidate-specific canary analysis, alert definitions |
| Operations | Read-only metrics triage, deployment and incident runbooks, reviewed rollback procedure |

## Scale and maturity

The repository contains no capacity benchmark or load-test evidence for million-user workloads. The five-replica production rollout is an example manifest, not a measured capacity result. There is no live production deployment, verified disaster recovery, or production-grade identity and multi-tenancy. Treat this as a working reference platform and a foundation for further validation—not as a turnkey system proven at enterprise scale.

## Quick start

Requirements: Python 3.13, Git and Docker with Compose for the database-backed control plane. Kubernetes is optional for local development.

```bash
git clone https://github.com/FarnazNK/production-engineering-platform.git
cd production-engineering-platform
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn factory.api:app --host 127.0.0.1 --port 8080
```

API documentation: http://127.0.0.1:8080/docs

Reference interface: http://127.0.0.1:8080/ui

| Endpoint | Purpose |
| --- | --- |
| GET /healthz | Liveness |
| GET /readyz | Reference workload readiness |
| GET /api/v1/ping | Versioned reference endpoint |
| GET /api/ping | Compatibility endpoint |
| GET /ui | Reference browser interface |
| GET /metrics | Internal Prometheus telemetry |

### Generate a service

```bash
python -m factory.cli new-service orders-api --owner platform
cd services/orders-api
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The generator creates local service source, tests, dependency files, a Dockerfile and catalog metadata. It does not create remote repositories or deploy services.

### Database-backed control plane

From the repository root:

```bash
python scripts/local_secrets.py
docker compose up --build
```

The control plane listens on localhost:8081. The migration container applies the database schema and provisions restricted runtime and cleanup roles before startup. The control plane uses a bounded pool; readiness verifies the database schema and token configuration. Service registration at POST /api/v1/services requires a bearer token and an Idempotency-Key header. Repeated requests with the same key and payload return the stored result; conflicting payloads are rejected within the 24-hour retention window. A separate maintenance service removes expired keys hourly through an execute-only database function, with a fixed search path and a maximum batch of 1,000 records. It cannot directly read or modify tables. The runtime role cannot execute the cleanup function or alter the schema. The database is not exposed on a host port.

See [data lifecycle and control plane](docs/data.md) for configuration, migration and integration-test instructions.

### Browser and production automation

Run the reference workload on localhost:8080 before the browser journey:

```bash
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m agents.browser
```

The browser agent captures desktop and mobile screenshots. The production triage agent reads bounded Prometheus queries through a configurable loopback endpoint:

```bash
python -m agents.production
```

These are deterministic automation agents, not autonomous LLM agents. Production triage provides recommendations without changing infrastructure. See [engineering automation](docs/agents.md).

## Release workflow

1. Review changes through a pull request and run CI.
2. Build, scan and publish a container image to GitHub Container Registry.
3. Promote the immutable image digest into staging with `python scripts/promote.py staging IMAGE@sha256:DIGEST`.
4. Verify staging health, smoke tests and monitoring evidence.
5. Promote the same previously merged staging digest to production in a separate reviewed pull request.
6. Reconcile production through Argo CD. Subsequent releases use 20% and 50% replica-weighted canary steps and candidate-specific Prometheus analysis.
7. Abort unhealthy rollouts and reconcile an approved recovery change in Git.

The first release establishes a baseline. The promotion utility validates desired state, not live health. Replace initial image placeholders before deployment.

## Verification

The [verified CI run](https://github.com/FarnazNK/production-engineering-platform/actions/runs/48600279473) for implementation commit `44b19a5` completed both verification and publishing jobs successfully.

| Check | Result |
| --- | --- |
| PostgreSQL migrations, concurrent idempotency, restricted roles, API replay/conflict and expiry cleanup | 3 integration tests passed |
| Python test suite | 16 passed, 3 database-dependent tests skipped in the separate non-database run |
| Statement coverage | 51% in the Python suite; 25% in the separate database integration run |
| Playwright browser journey | Passed |
| Dependency consistency and Python compilation | Passed |
| Reference image build and HTTP smoke test | Passed |
| Trivy high/critical security gates for reference test and release images | Passed |
| Staging and production manifest rendering | Passed |
| Release publication to GHCR | Passed |

The coverage figures describe separate runs and must not be added together. Coverage remains an improvement area. The promotion check is pull-request-specific and was skipped on this push. CI verification does not establish live Kubernetes deployment, gateway integration, production rollback or disaster recovery. The control-plane container is not independently scanned by the current image pipeline.

## Repository structure

```text
factory/                  Reference API, control plane, idempotency and CLI
agents/                   Browser automation and production triage
migrations/               Alembic migration environment and revisions
tests/                    Automated and database integration tests
scripts/                  Release promotion, smoke tests and local credentials
deploy/
  base/                   Shared Kubernetes service
  staging/                Staging workload and network policy
  production/             Canary rollout, analysis and availability controls
  gateway/                Envoy Gateway and HTTPRoute definitions
  observability/          Prometheus settings and alert definitions
gitops/                   Argo CD application examples
catalog/                  Service ownership metadata
docs/                     Engineering and operational documentation
.github/                  CI workflows and repository governance
compose.yaml              Local PostgreSQL and control plane
Dockerfile                Reference runtime image
Dockerfile.control        Control plane runtime image
```

## Security and operating boundaries

Runtime containers are configured to run without root privileges. Kubernetes manifests include restricted pod security, dropped capabilities, read-only root filesystems and network policies. Local credentials are generated separately and excluded from Git. The database-backed API uses parameterized SQL, transactional request deduplication and separate owner, runtime and execute-only cleanup roles. Cleanup uses a schema-qualified SECURITY DEFINER function with a fixed search path, revoked public execution and validated batch size. Security scanning blocks image publishing when the configured vulnerability threshold is exceeded.

Keep the reference service and metrics on a restricted network. The local control plane uses a single operator token, not production-grade identity or multi-tenant authorization. Production exposure requires TLS, stronger identity and authorization, verified production database grants, network enforcement, monitored backups and recovery procedures. See [SECURITY.md](SECURITY.md).

## Documentation

- [Deployment and Kubernetes setup](docs/deployment.md)
- [Gateway and load balancing](docs/gateway.md)
- [Database migrations and idempotency](docs/data.md)
- [Browser automation and production triage](docs/agents.md)
- [Production operations and incident response](docs/operations.md)
- [Engineering roadmap](docs/roadmap.md)

## Scope and cost

The implemented platform can run locally using open-source software. No paid AWS resources, hosted AI inference or subscriptions are required. GitHub-hosted usage is subject to GitHub's applicable allowances.

Live cloud infrastructure, autonomous local-model agents, a full developer portal, durable workflow orchestration, production identity, precise traffic-weighted canaries and tested disaster recovery remain future work. Candidate technologies for optional local AI workflows include LangGraph, Ollama and self-hosted retrieval; these are not integrated dependencies. No live production deployment is claimed.
