from agents.production import assess


def test_missing_metrics_fail_closed():
    assert assess({})["status"] == "insufficient_evidence"
    assert assess({"requests_per_second": 0, "errors_per_second": 0, "p95_seconds": 0.1})["status"] == "insufficient_evidence"


def test_degraded():
    assert assess({"requests_per_second": 10, "errors_per_second": 1, "p95_seconds": 0.1})["status"] == "degraded"


def test_healthy_sample():
    assert assess({"requests_per_second": 10, "errors_per_second": 0, "p95_seconds": 0.1})["status"] == "healthy_sample"
