# Security

Report vulnerabilities privately to the repository owner. Do not publish credentials, customer information or exploitable details in public issues.

The reference service is an unauthenticated, stateless lab workload. Do not expose it or its metrics publicly. Privileged operations require separate authenticated services, scoped authorization and audit logs.

Use short-lived credentials, restricted service accounts, network isolation, reviewed production promotions, dependency scanning and immutable images. Never store credentials in source control. Verify dependency advisories, action provenance, image signatures and SPDX attestations (see [deployment guide](docs/deployment.md#verify-a-release-before-promotion)), TLS, backups and restore procedures before production use. Automated scans do not establish that software is free of vulnerabilities.
