#!/usr/bin/env bash
set -euo pipefail
base="${1:-http://127.0.0.1:8080}"
for path in healthz readyz api/v1/ping; do
  curl --fail --silent --show-error --max-time 5 "$base/$path"
done
