# Deployment

Use a disposable Kubernetes environment for verification. Install Kind, kubectl, Helm and the Argo Rollouts plugin. Review and pin compatible chart versions before installing the controllers. Kind's default network plugin may not enforce NetworkPolicy; select a compatible CNI and test isolation.

```bash
kind create cluster --name factory-lab
kubectl config use-context kind-factory-lab
helm repo add argo https://argoproj.github.io/argo-helm
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install argo-cd argo/argo-cd -n argocd --create-namespace
helm upgrade --install argo-rollouts argo/argo-rollouts -n argo-rollouts --create-namespace
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace -f deploy/observability/values.yaml
kubectl apply -f deploy/observability/alerts.yaml
```

Verify the Prometheus service DNS against the analysis template. Configure registry read access without committing credentials. Merge a staging promotion with an actual published digest, then apply the Argo CD application examples and sync staging manually. Verify rendered images and rollout health. For real production use separate clusters and restricted Argo CD projects, not the example default project.

```bash
kubectl -n factory-staging rollout status deployment/reference-api
kubectl -n factory-staging port-forward svc/reference-api 8080:8080
# In another terminal
bash scripts/smoke.sh
bash scripts/load.sh
```

Record staging evidence and submit a separate reviewed production promotion. Manually sync production only after approval. Generate representative traffic to the lab service to exercise candidate analysis on subsequent releases. Verify failed canary behavior before permitting production traffic. The first rollout establishes a baseline; it does not exercise the canary steps.

## Verify a release before promotion

Use the digest from a successful **publish** job's step summary, not a mutable tag. Verification builds once, exports a single-image OCI layout using Skopeo, copies it without changing its manifest digest to a disposable loopback-only registry and smoke-tests that exact digest, scans that layout with Trivy, and generates its SPDX SBOM. Only main pushes upload the one-day artifact for publication. The publish job checks the archive checksum and local manifest digest, copies with `--preserve-digests`, and checks the registry manifest digest before signing. A Docker configuration ID is not a registry manifest digest; the loopback registry is HTTP only, carries no credentials and is stopped after the smoke test. GHCR access still requires authenticated TLS.

Install Cosign (the workflow pins v2.6.0) and verify both the signature and SPDX attestation against the exact repository workflow identity and GitHub OIDC issuer. For this repository:

```bash
IMAGE='ghcr.io/farnaznk/production-engineering-platform/reference-api@sha256:REPLACE_WITH_PUBLISHED_DIGEST'
IDENTITY='https://github.com/FarnazNK/production-engineering-platform/.github/workflows/ci.yml@refs/heads/main'
ISSUER='https://token.actions.githubusercontent.com'
cosign verify --certificate-identity "$IDENTITY" --certificate-oidc-issuer "$ISSUER" "$IMAGE"
cosign verify-attestation --type spdxjson --certificate-identity "$IDENTITY" \
  --certificate-oidc-issuer "$ISSUER" "$IMAGE"
python scripts/promote.py staging "$IMAGE"
```

Stop if either verification fails. Repeat verification before production promotion and review the staging evidence. For private packages, authenticate using existing scoped registry credentials; never commit them. The local promotion script remains offline and does not itself verify signatures. A successful main push is required to establish evidence for this new release workflow. Public Sigstore keyless signing uses GitHub's existing OIDC identity, with no extra account or signing secret.

## Pod drain and termination

Both overlays use an exec preStop hook: `touch /run/factory/draining; sleep 10`. The Alpine image provides BusyBox touch and sleep; CI invokes both inside the non-root, read-only reference container and checks readiness, liveness and the API while draining. A 1 MiB memory-backed emptyDir at /run/factory is the only added writable mount, with fsGroup 65532 so the non-root process and hook can write the marker. Startup clears a stale marker after a container restart. The hook is portable across Kubernetes versions that support exec lifecycle hooks, unlike native sleep hooks which depend on the target version.

The marker immediately makes /readyz return 503 without disabling liveness or active requests. The 10-second delay allows endpoint removal to propagate before Kubernetes sends SIGTERM. Uvicorn then has up to 10 seconds for graceful shutdown; the pod's 35-second grace period includes both phases and 15 seconds of margin. The delay is a lab starting point, not a guaranteed propagation bound. During cluster testing, generate representative traffic, delete a ready pod or update a Rollout, observe EndpointSlice readiness/terminating conditions and measure dropped or incomplete requests. Tune the delay and grace period from measured propagation and request duration. CI checks marker behavior and renders manifests, not actual cluster termination timing.
