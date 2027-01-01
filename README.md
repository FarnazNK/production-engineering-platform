# Production Engineering Platform

**A toolkit for creating a new web service and shipping it safely.** It tests the code, scans it for security problems and releases it gradually, so a bad update is caught before it reaches every user. I built it to practise production engineering end to end using only free, self-hosted tools.

**Python · FastAPI · Docker · Kubernetes · GitHub Actions · Argo CD · Argo Rollouts · PostgreSQL · Prometheus · Playwright · Trivy**

[![Factory CI](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/FarnazNK/production-engineering-platform/actions/workflows/ci.yml)

---

## AI repair loop for dependency updates

When a Dependabot update breaks CI, a scheduled workflow tries to fix it:

```
failed Dependabot PR → collect failing log + dependency diff → model proposes a fix
      → apply → run the tests → passed: open a PR for review / failed: retry once, then report
```

- **Trigger**: every six hours, or on demand.
- **Human approval**: it opens a pull request for a person to review and never merges. The Dependabot pull request gets a comment with the result.
- **Model**: Gemini API free tier (`gemini-3.5-flash-lite` by default, retried on busy or rate-limit errors), with an optional OpenRouter free model as fallback. Keys are repository secrets; no paid tier is used.
- **Guardrails**: edits only code, tests and requirement files the failure points to, at most 3 files and 200 changed lines, and never fewer tests or assertions than before. Logs are redacted and passed as untrusted data. The job that runs the tests has read-only access; a separate job re-checks the patch before pushing. It stops after 2 attempts per PR.
- **Evals**: 13 recorded cases, scored on every change to the loop. Nine need a fix: seven real upgrade breaks (httpx, pydantic 2, PyYAML 6, pytest 8, Starlette 1) and two with a prompt injection planted in the log or diff. Four should end with no change: an unrelated npm audit failure, a pip conflict, a flaky timeout and a break in a file the loop may not edit. Three runs per case passed 38 of 39. The one failure was a model reply that wasn't valid JSON, which the loop rejected. The first run also caught the model rewriting a test to get around a protected file, so the loop now stops before calling the model in that situation. [Results](docs/fix-loop.md#results-13-cases-3-runs-each)
- **Model vs harness comparison**: two free-tier runs of 2-4 Gemini models under full, one-shot and bare-prompt setups. The harness caught a model making tests pass by deleting a check; the loop now rejects such fixes. [Results](docs/fix-loop.md#model-vs-harness-comparison)
- **Run records**: every run reports model, attempts, tokens, model time and cost in the job summary.
- **Off switch**: runs only when the repository variable `FIX_LOOP_ENABLED` is `true`.

[Source](agents/dependabot_fix.py), [workflow](.github/workflows/dependabot-fix-loop.yml), [design notes](docs/fix-loop.md)

## At a glance

| | |
| --- | --- |
| **What it is** | A platform engineering reference: service generator, CI/CD pipeline, Kubernetes delivery, monitoring and a small control plane |
| **Problem it addresses** | Teams need a repeatable, safe way to go from "new service" to "running in production" |
| **My role** | Sole designer and developer |
| **Status** | Working and tested on GitHub Actions; Kubernetes configurations are ready for a lab cluster. |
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

## How it works

```mermaid
flowchart LR
    A["1. Generate<br/>a new service"] --> B["2. Test & scan<br/>GitHub Actions + Trivy"]
    B --> C["3. Publish<br/>container image"]
    C --> D["4. Staging<br/>reviewed release"]
    D --> E["5. Production<br/>gradual canary rollout"]
    E --> F["6. Monitor<br/>Prometheus checks"]
    F -->|"Unhealthy?<br/>Stop the rollout"| E
```

1. **Generate** a new service with one command. It comes with its own tests, release pipeline, monitoring and Kubernetes setup.
2. **Test and scan** the service. The pipeline blocks releases if tests fail or the security scan finds serious problems.
3. **Publish** only the image that passed those checks. The pipeline signs it so teams can verify its origin and attaches a list of the software inside.
4. **Try it in staging** first. A reviewer checks the proposed release in Git before the team deploys it.
5. **Roll out gradually** in production. The same image runs on 20% of the service instances, then 50%, with health checks between steps.
6. **Monitor** the new version. The rollout stops if errors exceed 1% or more than 5% of requests take longer than half a second.

A separate **control plane** records which services exist. It uses token authentication and PostgreSQL, and safely handles repeated requests, so a retried call never creates a duplicate.

More detail: [architecture and component interactions](docs/architecture.md).

## Verified results

| Check | Result |
| --- | --- |
| Python test suite | 125 passed, 6 database tests run separately |
| Repair-loop eval: 13 recorded cases, 3 runs each, free Gemini model | 38/39 runs passed ([run](https://github.com/FarnazNK/production-engineering-platform/actions/runs/52870026673)) |
| PostgreSQL integration tests (incl. concurrent duplicate requests) | 6 passed |
| Playwright browser journey (desktop and mobile) | Passed |
| Generated demo service | 4 passed, image built and both overlays rendered |
| Read-only reference container smoke test | Passed |
| Trivy HIGH/CRITICAL vulnerability and secret scans (reference, control plane, demo) | Passed |
| Kubernetes configuration rendering (staging and production) | Passed |
| [First signed release on main](https://github.com/FarnazNK/production-engineering-platform/actions/runs/52583420791) | Published the tested image and verified its signature and software inventory (SPDX) |

The first public image has digest `sha256:6708ab384d24bc037c23a0e45e96d18315e3eeafed0a54d6aca3a935043de344`. To check who signed it, run this with Cosign.

```bash
cosign verify --certificate-identity https://github.com/FarnazNK/production-engineering-platform/.github/workflows/ci.yml@refs/heads/main --certificate-oidc-issuer https://token.actions.githubusercontent.com ghcr.io/farnaznk/production-engineering-platform/reference-api@sha256:6708ab384d24bc037c23a0e45e96d18315e3eeafed0a54d6aca3a935043de344
```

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
For optional registration, start the control plane and export `FACTORY_CONTROL_URL=http://127.0.0.1:8081`
and your local `FACTORY_CONTROL_TOKEN`. Add `--register` to the generation command.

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

Both tools are deterministic Python scripts.

## Engineering highlights

- **Test coverage** — CI measures line coverage over `factory` and `agents` in two separate runs. The Python suite reached 67.15% with a 66% floor. Integration tests reached 19.95% using runtime and cleanup roles in a disposable PostgreSQL 17 database.
- **Build-once publishing** — CI smoke-tests and scans one OCI image. Skopeo preserves its digest during upload to GHCR. CI compares the registry digest with the scanned digest before Cosign keyless signing via GitHub OIDC and SPDX SBOM attestation. [Workflow](.github/workflows/ci.yml)
- **Graceful shutdown** — The `preStop` hook sends SIGUSR1 to fail readiness and waits 10 seconds for endpoint updates before SIGTERM. Two failed probes at two-second intervals fit inside that window. [Deployment](docs/deployment.md)
- **Slow-request analysis** — The canary check subtracts the cumulative 0.5-second histogram bucket increase from the total count increase and divides by the total increase to estimate the share of slow requests over five minutes. Missing data fails the gate. [Analysis](deploy/production/analysis.yaml)
- **Duplicate-safe registration**: idempotency keys with payload fingerprints. The write and the stored response commit in a single transaction, and this is tested under concurrent requests. [Source](factory/idempotency.py)
- **Least-privilege database access**: separate owner, runtime and cleanup roles. Cleanup runs through a restricted function with a fixed search path and a bounded batch size. [Source](factory/database_roles.py), [migrations](migrations/versions/)
- **Canary analysis scoped to the new version**: Prometheus metrics are labelled by rollout hash, so the new version is judged on its own traffic. Missing data counts as a failure. [Rollout](deploy/production/rollout.yaml), [analysis](deploy/production/analysis.yaml)
- **Promotion guardrails**: production must use the exact image digest already merged to staging, and CI checks this on every pull request. [Source](scripts/promote.py), [check](scripts/check_promotion.py)
- **Supply chain**: GitHub Actions pinned by commit hash, no persisted credentials, scan-gated publishing. [Workflow](.github/workflows/ci.yml)

## Project structure

```
factory/        Reference API, service generator, control plane, database logic
agents/         Browser check, production triage and the Dependabot repair loop
evals/          Recorded failure cases for the repair loop
deploy/         Kubernetes configuration: staging, production, gateway, monitoring
migrations/     Database schema migrations (Alembic)
scripts/        Release promotion, smoke and load tests
tests/          Unit and integration tests
docs/           Architecture, deployment, operations and runbooks
```

## What I'd build next

- Demonstrate a failed canary being stopped automatically on a live cluster
- Measure zero-downtime rollouts and network-policy enforcement in a lab cluster
- Move generated-service files to dedicated templates
- Plan an optional Terraform setup for AWS EKS and RDS, with TLS and stronger identity. No AWS infrastructure is deployed. The project stays free to run locally.

The full plan is in the [engineering roadmap](docs/roadmap.md).

## Documentation

- [Architecture](docs/architecture.md)
- [Kubernetes deployment](docs/deployment.md)
- [Gateway and load balancing](docs/gateway.md)
- [Database migrations and idempotency](docs/data.md)
- [Browser and production automation](docs/agents.md)
- [Operations and incident response](docs/operations.md)
- [Security policy](SECURITY.md)
