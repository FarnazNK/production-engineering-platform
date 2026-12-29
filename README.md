# Production Engineering Platform

**A toolkit for creating a new web service and shipping it safely.** It tests the code, scans it for security problems and releases it gradually, so a bad update is caught before it reaches every user. I built it to practise production engineering end to end using only free, self-hosted tools.

**Python · FastAPI · Docker · Kubernetes · GitHub Actions · Argo CD · Argo Rollouts · PostgreSQL · Prometheus · Playwright · Trivy**

[![Factory CI](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml)

---

## At a glance

| | |
| --- | --- |
| **What it is** | A platform engineering reference: service generator, CI/CD pipeline, Kubernetes delivery, monitoring and a small control plane |
| **Problem it addresses** | Teams need a repeatable, safe way to go from "new service" to "running in production" |
| **My role** | Sole designer and developer |
| **Status** | Local and GitHub Actions checks, with Kubernetes manifests rendered for lab testing |
| **Cost to run** | Free: no paid cloud services required |

## Skills demonstrated

- **CI/CD pipelines**: GitHub Actions with automated tests, container builds, security scanning and gated image publishing
- **Kubernetes**: staging and production environments, canary releases, network policies, pod security hardening
- **Safe releases**: automated canary analysis that checks error rates and slow requests before a new version goes further
- **Infrastructure security**: non-root, read-only containers; least-privilege database roles; vulnerability and secret scanning; pinned dependencies
- **Backend engineering**: FastAPI services, PostgreSQL, database migrations, protection against duplicate requests
- **Observability**: Prometheus metrics, alerts and an automated health-triage tool
- **Testing**: unit, database integration, browser (Playwright) and container smoke tests
- **GitOps**: Argo CD with reviewed, Git-driven deployments

## Architecture

```mermaid
flowchart LR
    A["1. Generate<br/>a new service"] --> B["2. Test & scan<br/>GitHub Actions + Trivy"]
    B --> C["3. Publish<br/>container image"]
    C --> D["4. Staging<br/>reviewed release"]
    D --> E["5. Production<br/>gradual canary rollout"]
    E --> F["6. Monitor<br/>Prometheus checks"]
    F -->|"Unhealthy?<br/>Stop the rollout"| E
```

1. **Generate**: a command-line tool creates a new FastAPI service with tests, ownership metadata, CI, metrics and Kubernetes overlays.
2. **Test & scan**: every change runs the test suite and a security scan. Images with high or critical vulnerabilities are blocked.
3. **Publish**: on main, CI pushes the scanned manifest to GHCR, compares digests, signs with Cosign and attests the SPDX inventory.
4. **Staging**: verify the signature and SBOM, review the staging digest in Git and manually sync Argo CD.
5. **Production**: the same image goes to production, where it starts on 20% of servers, then 50%, with health checks between steps.
6. **Monitor**: if errors exceed 1% or more than 5% of requests are slow, the rollout stops.

A separate **control plane** records which services exist. It uses token authentication and PostgreSQL, and safely handles repeated requests, so a retried call never creates a duplicate.

More detail: [architecture and component interactions](docs/architecture.md).

## Verified results

The two pytest runs measure line coverage over `factory` and `agents` separately.
The first run skips database cases and enforces a 66% floor. The second uses
a disposable PostgreSQL 17 database with runtime and cleanup roles.

| Check | Result |
| --- | --- |
| Python test suite | 38 passed, 6 skipped, 66.58% coverage |
| PostgreSQL integration tests (incl. concurrent duplicate requests) | 6 passed, 20.45% coverage |
| Playwright browser journey (desktop and mobile) | Passed |
| Generated demo service | 4 passed, image built and both overlays rendered |
| Read-only reference container smoke test | Passed |
| Trivy HIGH/CRITICAL vulnerability and secret scans (reference, control plane, demo) | Passed |
| Kubernetes configuration rendering (staging and production) | Passed |

## Quick start

Requirements: Python 3.13 and Git. Docker Compose for the control plane.

```bash
git clone https://github.com/FarnazNK/production-engineering-platform.git
cd production-engineering-platform
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn factory.api:app --host 127.0.0.1 --port 8080
```

Then open the [API docs](http://127.0.0.1:8080/docs) or the [status page](http://127.0.0.1:8080/ui).

**Generate a new service**

```bash
python -m factory.cli new-service orders-api --owner platform
cd services/orders-api
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Use the generated directory as a standalone repository for GitHub Actions.
Platform CI tests, renders, builds and scans a disposable demo without publishing it.
To register during generation, set FACTORY_CONTROL_URL to http://127.0.0.1:8081,
export FACTORY_CONTROL_TOKEN from your local credentials and append --register.
Registration is opt-in. A failed request leaves the generated directory in place.

**Start the control plane**

```bash
python scripts/local_secrets.py
docker compose up --build
```

The control plane runs on `localhost:8081`. The database is not exposed outside Docker.

**Run the automation tools**

```bash
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m agents.browser        # browser check with desktop and mobile screenshots
python -m agents.production     # read-only health triage (needs Prometheus port-forward)
```

Both tools are deterministic Python scripts, not AI agents.

## Engineering highlights

For technical reviewers:

- **Duplicate-safe registration**: idempotency keys with payload fingerprints. The write and the stored response commit in a single transaction, and this is tested under concurrent requests. [Source](factory/idempotency.py)
- **Least-privilege database access**: separate owner, runtime and cleanup roles. Cleanup runs through a restricted function with a fixed search path and a bounded batch size. [Source](factory/database_roles.py), [migrations](migrations/versions/)
- **Canary analysis scoped to the new version**: Prometheus metrics are labelled by rollout hash, so the new version is judged on its own traffic. Missing data counts as a failure. [Rollout](deploy/production/rollout.yaml), [analysis](deploy/production/analysis.yaml)
- **Promotion guardrails**: production must use the exact image digest already merged to staging, and CI checks this on every pull request. [Source](scripts/promote.py), [check](scripts/check_promotion.py)
- **Supply chain**: GitHub Actions pinned by commit hash, no persisted credentials, scan-gated publishing. [Workflow](.github/workflows/ci.yml)

## Project structure

```
factory/        Reference API, service generator, control plane, database logic
agents/         Browser check and production triage tools
deploy/         Kubernetes configuration: staging, production, gateway, monitoring
migrations/     Database schema migrations (Alembic)
scripts/        Release promotion, smoke and load tests
tests/          Unit and integration tests
docs/           Architecture, deployment, operations and runbooks
```

## Scope and next steps

- PR checks stop before GHCR publication. Confirm the registry digest, keyless signature and SPDX attestation after a successful main push using the [verification guide](docs/deployment.md).
- Verify Argo CD sync, PodMonitor scraping, candidate metrics, gateway routing and rollback on a live cluster.
- Measure drain timing, in-flight request completion and NetworkPolicy enforcement in a lab cluster.
- Run it on a live cluster to demonstrate a failed canary being stopped automatically
- Cloud infrastructure with Terraform (AWS EKS, RDS), TLS and stronger identity

The full plan is in the [engineering roadmap](docs/roadmap.md).

## Documentation

- [Architecture](docs/architecture.md)
- [Kubernetes deployment](docs/deployment.md)
- [Gateway and load balancing](docs/gateway.md)
- [Database migrations and idempotency](docs/data.md)
- [Browser and production automation](docs/agents.md)
- [Operations and incident response](docs/operations.md)
- [Security policy](SECURITY.md)

---

*This is an engineering reference project, not a hosted production service. CI renders the Kubernetes configurations. Live behavior requires a lab cluster.*
