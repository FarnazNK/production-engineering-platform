#!/usr/bin/env bash
set -euo pipefail
# Run only against a test environment you control.
base="${1:-http://127.0.0.1:8080}"
for ((i=0;i<300;i++)); do
  curl --max-time 2 --silent --show-error --fail "$base/api/v1/ping" >/dev/null
  sleep 1
done
