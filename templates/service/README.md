# SERVICE_NAME

Owner: SERVICE_OWNER

Install requirements-dev.txt, run python -m pytest, then uvicorn main:app.
Keep application routes under /api/ for request metrics.

Use this directory as the root of a separate GitHub repository. Its CI runs on
pull requests and main pushes. Main publishes to GHCR using the repository
token and OIDC. Verify the signature and SPDX attestation using the platform
deployment guide with this repository's workflow identity.

Set IMAGE to the verified GHCR image@sha256 digest. Run each command in a
separate change, merging and manually syncing staging with Argo CD first.
Check staging health and record smoke and monitoring evidence before production.

```sh
python scripts/promote.py staging "$IMAGE"
# After staging approval and verification
python scripts/promote.py production "$IMAGE"
```

From the platform checkout, append --service-path services/SERVICE_NAME to
target this service. Configure Argo CD to sync deploy/staging and deploy/production
in the service repository. Install Rollouts and the Prometheus operator first.
