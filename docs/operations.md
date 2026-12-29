# Production operations

## Release and rollback

Monitor application request rate, HTTP 5xx ratio, latency, candidate sample count, pod health and resource saturation. The analysis checks candidate-specific metrics; missing traffic fails the sample gate. Do not promote a release solely because it deployed successfully.

For an unhealthy canary, stop promotion and inspect Rollout and AnalysisRun status. If needed, abort with the Argo Rollouts plugin:

```bash
kubectl argo rollouts abort reference-api -n factory-production
kubectl argo rollouts get rollout reference-api -n factory-production
```

Verify the stable revision and service health. Restore the approved last-known-good desired state in Git and reconcile it with Argo CD. The staging-digest rule may require first restoring staging to that digest; use a documented, authorized emergency procedure if normal promotion is unsuitable. Database changes require separate recovery planning.

## Graceful pod termination

The staging Deployment and production Rollout set a drain marker before a 10-second preStop wait, then rely on Uvicorn's 10-second graceful shutdown timeout inside the 35-second pod grace period. Verify readiness drops, liveness remains healthy during the wait, and requests finish under representative traffic in a local cluster. See [deployment guide](deployment.md#pod-drain-and-termination). CI does not establish live drain timing.

## Incident management

Record user impact, severity, owner, timeline and affected version. Stabilize before investigation. Review recent changes, metrics and pod events. Communicate status, document the mitigation and create corrective actions. Keep credentials and private customer data out of public issues.

## Production readiness

Before real deployment, configure required reviews and checks, independent release authorization, restricted Argo projects, signed images and admission verification, network enforcement, TLS, authentication, rate limits, secret management, external availability checks, alert delivery, logs, traces, recovery objectives and tested backups. Verify disaster recovery and rollback exercises. The provided manifests and runbooks are not evidence of live operation.
