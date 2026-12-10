"""Read-only production triage with validated local endpoint configuration."""
import argparse
from dataclasses import dataclass
import json
import math
import os
import re
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.parse import urlencode, urlsplit


@dataclass(frozen=True)
class Settings:
    prometheus: str = "http://127.0.0.1:9090"
    namespace: str = "factory-production"
    latency_threshold: float = 0.5
    error_threshold: float = 0.01

    def __post_init__(self):
        url = urlsplit(self.prometheus)
        if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "::1")
                or url.username or url.password or url.path not in ("", "/")
                or url.query or url.fragment or not url.port):
            raise ValueError("Use an explicit loopback Prometheus HTTP port-forward")
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", self.namespace):
            raise ValueError("Invalid Kubernetes namespace")
        if not math.isfinite(self.latency_threshold) or self.latency_threshold <= 0:
            raise ValueError("Latency threshold must be positive and finite")
        if not math.isfinite(self.error_threshold) or not 0 < self.error_threshold <= 1:
            raise ValueError("Error threshold must be between zero and one")

    @classmethod
    def from_env(cls):
        return cls(os.getenv("FACTORY_PROMETHEUS_URL", cls.prometheus),
                   os.getenv("FACTORY_NAMESPACE", cls.namespace),
                   float(os.getenv("FACTORY_P95_THRESHOLD", str(cls.latency_threshold))),
                   float(os.getenv("FACTORY_ERROR_THRESHOLD", str(cls.error_threshold))))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def queries(settings):
    selector = '{namespace="' + settings.namespace + '"}'
    return {
        "requests_per_second": "sum(rate(factory_requests_total" + selector + "[5m]))",
        "errors_per_second": "sum(rate(factory_errors_total" + selector + "[5m]))",
        "p95_seconds": "histogram_quantile(0.95,sum by(le)(rate(factory_request_duration_seconds_bucket" + selector + "[5m])))",
    }


def query(expression, settings):
    client = build_opener(ProxyHandler({}), NoRedirect())
    url = settings.prometheus.rstrip("/") + "/api/v1/query?" + urlencode({"query": expression})
    with client.open(url, timeout=5) as response:
        body = response.read(262145)
    if len(body) > 262144:
        raise ValueError("Response exceeded limit")
    data = json.loads(body)
    if data.get("status") != "success" or data["data"]["resultType"] != "vector":
        raise ValueError("Unexpected metrics response")
    rows = data["data"]["result"]
    if len(rows) != 1:
        return None
    value = float(rows[0]["value"][1])
    return value if math.isfinite(value) and value >= 0 else None


def assess(metrics, settings=None):
    settings = settings or Settings()
    requests = metrics.get("requests_per_second")
    errors = metrics.get("errors_per_second")
    latency = metrics.get("p95_seconds")
    if any(v is None or not math.isfinite(v) or v < 0 for v in (requests, errors, latency)) or requests <= 0:
        return {"status": "insufficient_evidence", "recommendation": "Check telemetry and representative traffic."}
    if errors / requests > settings.error_threshold or latency > settings.latency_threshold:
        return {"status": "degraded", "recommendation": "Inspect rollout, logs and dependencies; request operator review."}
    return {"status": "healthy_sample", "recommendation": "Continue monitoring; sample is not a production readiness guarantee."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        parser.error(str(exc))
    metrics = {}
    for name, expression in queries(settings).items():
        try:
            metrics[name] = query(expression, settings)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            metrics[name] = None
    print(json.dumps({"metrics": metrics, **assess(metrics, settings)}, indent=2))


if __name__ == "__main__":
    main()
