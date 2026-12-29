# Architecture and component interactions

This guide describes the repository as implemented, distinguishing runnable local software, CI-verified behavior and Kubernetes desired state. The three architecture diagrams in the [README](../README.md#architecture) show separate execution areas.

## Component ownership

| Component | Responsibility | Source |
| --- | --- | --- |
| CLI | Generate a local service skeleton; no remote actions | [factory/cli.py](../factory/cli.py) |
| GitHub Actions | Test, build once, scan reference and control images, and publish/sign the verified reference OCI digest on main | [ci.yml](../.github/workflows/ci.yml) |
| Promotion | Update Kustomize image digest; verify production matches previously merged staging on PR | [promote.py](../scripts/promote.py), [check_promotion.py](../scripts/check_promotion.py) |
| Argo CD | Reconcile reviewed Git configuration through manual sync | [application.example.yaml](../gitops/application.example.yaml) |
| Kubernetes | Run stateless reference API behind a Service | [staging](../deploy/staging/), [production](../deploy/production/) |
| Gateway | Route staging HTTP requests to the reference API | [gateway.yaml](../deploy/gateway/gateway.yaml) |
| Argo Rollouts | Manage candidate replicas and evaluate Prometheus metrics | [rollout.yaml](../deploy/production/rollout.yaml), [analysis.yaml](../deploy/production/analysis.yaml) |
| Prometheus | Scrape production pod metrics and identify candidates by rollout hash | [podmonitor.yaml](../deploy/production/podmonitor.yaml) |
| Control plane | Register service metadata locally, not orchestrate deployments | [control.py](../factory/control.py) |
| PostgreSQL | Persist registrations and deduplicated responses | [idempotency.py](../factory/idempotency.py) |
| Browser / triage | Local read-only checks and operational recommendations | [browser.py](../agents/browser.py), [production.py](../agents/production.py) |

## Release sequence

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant Git as GitHub
    participant CI as GitHub Actions
    participant Reg as GHCR
    participant CD as Argo CD
    participant K as Kubernetes
    Dev->>Git: Commit reference code / reviewed PR
    Git->>CI: Trigger workflow
    CI->>CI: Tests, build, smoke, Trivy
    CI->>Reg: Preserve scanned OCI digest on main; sign and attest
    Reg-->>Dev: Immutable digest + signature + SPDX attestation
    Dev->>Dev: Verify signature and attestation
    Dev->>Git: Reviewed staging digest change
    Dev->>CD: Manually sync staging
    CD->>K: Apply staging configuration
    K->>Reg: Pull exact image digest
    Dev->>K: Verify health and staging evidence
    Dev->>Git: Separate production promotion PR
    Git->>CI: Check previously merged staging digest
    Dev->>CD: Manually sync reviewed production state
    CD->>K: Apply Rollout configuration
```

## Registration sequence

```mermaid
sequenceDiagram
    actor O as Local operator
    participant A as FastAPI
    participant P as Connection pool
    participant D as PostgreSQL
    O->>A: POST services + bearer + idempotency key
    A->>A: Validate input and credentials
    A->>P: Borrow bounded connection
    P->>D: Begin transaction and lock key
    alt New or expired key
        D->>D: Insert service and store response
        D-->>A: Commit result
        A-->>O: 201, replayed=false
    else Same payload within retention
        D-->>A: Stored response
        A-->>O: 201, replayed=true
    else Different payload within retention
        D-->>A: Roll back
        A-->>O: 409 conflict
    end
```

Duplicate service names also return 409. Connection or database errors return 503. The cleanup worker invokes a bounded expiry function under a separate role and skips locked rows. It cannot directly read or modify registry tables.

## Failure handling and validation boundaries

| Failure | Designed behavior | Evidence / limitation |
| --- | --- | --- |
| Tests or Trivy gate fail | Stop reference image publishing | CI workflow; new artifact and signing gates require a successful main run |
| Database unavailable / pool exhausted | Control-plane readiness or registration returns 503 | API implementation; missing configuration tested, live outage exercise still needed |
| Concurrent duplicate request | Atomic stored response or conflict | PostgreSQL integration tests |
| Expired key | Reuse allowed, original service records retained | Integration tests |
| Pod termination | preStop marks readiness unavailable, waits 10 seconds, then Uvicorn drains | Unit/container checks configured; live endpoint propagation and request continuity need cluster testing |
| Candidate lacks traffic or exceeds error / slow thresholds | Canary analysis fails | Manifest rendering verified; live failure exercise needed |
| Missing or invalid triage telemetry | Insufficient evidence; no automatic remediation | Agent tests and implementation |
| Gateway or network isolation failure | Operator investigation | Live gateway and CNI enforcement not yet verified |

## Trust boundaries

- Local control plane: host loopback port 8081; database traffic stays on the Compose network. Single bearer token, not multi-tenant identity.
- Kubernetes: staging and production namespaces, restricted pod settings, reference workload ingress policies and denied pod egress. Gateway ingress exception is applied separately. Actual enforcement depends on the CNI.
- Production metrics: PodMonitor scrapes reference pods, with rollout hash relabeling. The triage CLI queries a loopback Prometheus endpoint; it has no infrastructure write capability.
- GitHub: verification permissions are read-only; publishing receives package and OIDC write permissions only on main pushes. Manual runs verify without publishing.
- Deployment examples: image placeholders need actual release digests. Both example Argo CD applications target the current cluster; separate production clusters and scoped Argo CD projects are recommended for real deployment.

No live production environment, throughput benchmark, verified disaster recovery, or autonomous LLM-based remediation is claimed. All core software is locally runnable without paid cloud infrastructure.

Related: [Deployment](deployment.md), [Gateway](gateway.md), [Data lifecycle](data.md), [Automation](agents.md), [Operations](operations.md).
