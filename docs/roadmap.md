# Engineering roadmap

The project deliberately stays free to run locally. The cloud design is a future exercise.

| Capability | Acceptance criteria |
| --- | --- |
| Core factory | Python API, generator, tests and CI verified |
| Artifact promotion | Scanned immutable image staged and reviewed before production |
| Production delivery | Successful and failed canary demonstrated in a lab |
| AWS infrastructure (planned) | Design an optional Terraform setup for EKS and RDS in an isolated VPC with scoped IAM. No AWS resources are deployed. |
| API gateway and traffic | Authenticated routes, TLS, load balancing, rate limits and contract tests |
| Data lifecycle | Alembic migrations, backward-compatible changes, resumable backfills and verified restores |
| Idempotency | Persistent transactional keys, payload matching and concurrency tests |
| Browser engineering | Playwright journeys, accessibility and visual regression tests |
| Production intelligence | Read-only telemetry agents, incident correlation and approval-gated remediation |
| Reliability and recovery | SLOs, alert routing, tracing, capacity tests and disaster recovery drills |
| Developer experience | Reusable templates, service catalog, portal and durable workflows |

The repository implements the initial factory increment; later capabilities are requirements, not completed features.

## Next steps

Move generated-service files to dedicated templates and a shared runtime module so platform edits don't silently change new services.
