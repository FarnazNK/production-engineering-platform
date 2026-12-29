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

## Verify before promotion

On main pushes CI transfers the smoke-tested, Trivy-scanned OCI layout and its
SPDX JSON to the publish job. Skopeo preserves the manifest digest and CI
compares the GHCR manifest with the verify job output before keyless signing.
Copy the immutable reference from a successful publish summary into IMAGE.
With Cosign 3 and registry read access, require both checks to succeed.
For a standalone service substitute its trusted repository in the identity.

```bash
set -euo pipefail
identity=https://github.com/FarnazNK/production-engineering-platform/.github/workflows/ci.yml@refs/heads/main
trust=(--certificate-identity "$identity" --certificate-oidc-issuer https://token.actions.githubusercontent.com)
cosign verify "${trust[@]}" "${IMAGE:?set IMAGE to image@sha256 digest}"
cosign verify-attestation "${trust[@]}" --type spdxjson "$IMAGE" > verified.json
jq -r '.payload' verified.json | base64 -d | jq '.predicate'
```

Review the verified package inventory before submitting the staging change.

## Termination

Both overlays use an exec hook with Alpine BusyBox /bin/sh and /bin/sleep,
which work on a read-only filesystem without a Kubernetes sleep-hook version
dependency. Keep the single Uvicorn process as PID 1. SIGUSR1 makes readiness
fail while requests continue for 10 seconds of endpoint propagation. Kubelet
then sends SIGTERM. Uvicorn has 10 seconds for outstanding requests within
the 30-second pod grace period. Measure propagation under load in the lab.

## Rehearse publication

In GitHub Actions, select **Factory CI → Run workflow**, choose the PR branch,
enable **dry_run_publish** and start the run. From the checked-out branch:

```bash
gh workflow run ci.yml --ref "$(git branch --show-current)" -f dry_run_publish=true
```

The default is false. With the input enabled, verification uploads the OCI
layout and inventory. After both platform checks pass, the read-only
dry-run-publish job downloads them, installs Skopeo and Cosign, compares
the manifest digest with the verify output and validates the package inventory
against the SPDX 2.3 schema. Check the run summary for the verified digest.
Registry login, push, signing and attestation run exclusively on main pushes.

## Verification boundaries

PR checks build, smoke-test and scan the reference image and generate its SBOM.
They also scan the control plane and run the generated demo's tests, build,
scan and manifest rendering. PR checks stop before GHCR publication. A manual
rehearsal checks artifact transfer and integrity. Confirm the actual GHCR
digest, keyless signature and attestation after the main push.

In a lab cluster, verify Argo CD sync, PodMonitor scraping, candidate metrics,
gateway routing, NetworkPolicy enforcement and rollback. Measure endpoint
removal and in-flight request completion under load. Exercise a failed canary
and confirm that Argo Rollouts stops it automatically.
