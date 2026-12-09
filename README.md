# Production Engineering Platform

A Python-based software factory that standardizes service creation, automated testing, container builds, security scanning, release promotion, GitOps and production monitoring.

## Architecture

```mermaid
flowchart LR
    A[Service generator] --> B[GitHub pull request]
    B --> C[CI and security checks]
    C --> D[GHCR image digest]
    D --> E[Staging]
    E --> F[Reviewed promotion]
    F --> G[Argo Rollouts]
    G --> H[Production workload]
    H --> I[Prometheus]
    I --> J[Incident response]
```

## Components

| Area | Implementation |
| --- | --- |
| Reference workload | Python, FastAPI, Uvicorn, OpenAPI |
| Developer tooling | CLI service generator and ownership metadata |
| Testing | Pytest, smoke tests, promotion validation |
| Build and delivery | GitHub Actions, Docker, GHCR |
| Security | Non-root containers, restricted pod security, immutable image references, vulnerability checks |
| Deployment | Kubernetes, Kustomize, Argo CD, Argo Rollouts |
| Reliability | Request counters, error rates, latency histograms, canary analysis, alerts and operational runbooks |

## Local development

Python 3.13 is the target runtime.

```bash
git clone https://github.com/FarnazNK/production-engineering-platform.git
cd production-engineering-platform
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn factory.api:app --host 127.0.0.1 --port 8080
```

Open http://127.0.0.1:8080/docs for the API documentation.

| Endpoint | Purpose |
| --- | --- |
| /healthz | Liveness |
| /readyz | Readiness of the stateless reference workload |
| /api/v1/ping | Versioned reference endpoint |
| /api/ping | Compatibility endpoint |
| /metrics | Internal Prometheus telemetry |

## Generate a service

```bash
python -m factory.cli new-service orders-api --owner platform
cd services/orders-api
python -m pytest -q
```

The generator creates a local FastAPI service, tests, dependency files, Dockerfile, service metadata and documentation. It does not create remote repositories or deploy services.

## Release workflow

1. Review changes through a pull request and run CI.
2. Build, scan and publish a release image to GHCR.
3. Promote its immutable digest into staging using `python scripts/promote.py staging IMAGE@sha256:DIGEST`.
4. Verify actual staging health, smoke tests and monitoring evidence.
5. Promote the same previously merged staging digest to production in a separate reviewed pull request.
6. Reconcile production through Argo CD. Subsequent releases use 20% and 50% replica-weighted canaries with candidate-specific Prometheus analysis.
7. Abort unhealthy releases and reconcile an approved recovery change in Git.

The first release establishes a baseline. Exact traffic weighting requires a traffic router. The promotion utility validates desired state, not live health. Initial image digests must be configured before deployment.

## Repository layout

```text
factory/                 Reference API and service generator
tests/                   Automated tests
scripts/                 Release promotion and verification
.github/                 CI and repository governance
deploy/                  Kubernetes environments and monitoring
gitops/                  Argo CD application definitions
catalog/                 Service metadata
docs/                    Deployment, operations and roadmap
Dockerfile               Runtime image
requirements*.txt        Dependency declarations
```

## Security and operating boundaries

The reference service is stateless and contains no privileged production operations. Keep it and its metrics endpoint on a restricted network; do not expose it to the public internet without authentication, TLS and appropriate gateway policies. No credentials belong in Git. See [SECURITY.md](SECURITY.md), [deployment instructions](docs/deployment.md) and [operations](docs/operations.md).

## Local platform extensions

- [PostgreSQL control plane](docs/data.md): versioned authenticated registration API, transactional idempotency and Alembic migrations.
- [Gateway and load balancing](docs/gateway.md): Envoy Gateway / Kubernetes Gateway API reference manifests.
- [Engineering automation](docs/agents.md): bounded read-only Prometheus triage and local Playwright browser verification.
- Free local operation: Docker Compose, PostgreSQL, Kind and open-source components. No AWS resources or paid inference services are created.

## Implementation status

The reference API, service generator and promotion logic have automated tests. CI, container builds and Kubernetes integration require execution in their target environments. No cloud resources or live production services are provisioned by this repository.

The local control plane, browser journey, deterministic triage agent and gateway manifests are implemented but require integration verification. AWS provisioning, autonomous AI agents, full developer portal, production TLS/authentication and externally routed canaries remain future work described in the [roadmap](docs/roadmap.md).
