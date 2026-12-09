"""Read-only production triage using bounded Prometheus queries."""
import argparse
import json
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.parse import urlencode


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


QUERIES = {
    "requests_per_second": 'sum(rate(factory_requests_total{namespace="factory-production"}[5m]))',
    "errors_per_second": 'sum(rate(factory_errors_total{namespace="factory-production"}[5m]))',
    "p95_seconds": 'histogram_quantile(0.95,sum by(le)(rate(factory_request_duration_seconds_bucket{namespace="factory-production"}[5m])))',
}


def query(expression):
    import math
    client = build_opener(ProxyHandler({}), NoRedirect())
    url = "http://127.0.0.1:9090/api/v1/query?" + urlencode({"query": expression})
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


def assess(metrics):
    requests = metrics.get("requests_per_second")
    errors = metrics.get("errors_per_second")
    latency = metrics.get("p95_seconds")
    if requests is None or errors is None or latency is None or requests <= 0:
        return {"status": "insufficient_evidence", "recommendation": "Check telemetry and representative traffic."}
    if errors / requests > 0.01 or latency > 0.5:
        return {"status": "degraded", "recommendation": "Inspect rollout, logs and dependencies; request operator review."}
    return {"status": "healthy_sample", "recommendation": "Continue monitoring; sample is not a production readiness guarantee."}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    metrics = {}
    for name, expression in QUERIES.items():
        try:
            metrics[name] = query(expression)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            metrics[name] = None
    print(json.dumps({"metrics": metrics, **assess(metrics)}, indent=2))


if __name__ == "__main__":
    main()
