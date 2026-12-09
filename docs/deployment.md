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
