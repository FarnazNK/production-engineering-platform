from agents.production import assess


def test_missing_metrics_fail_closed():
    assert assess({})["status"] == "insufficient_evidence"
    assert assess({"requests_per_second": 0, "errors_per_second": 0, "p95_seconds": 0.1})["status"] == "insufficient_evidence"


def test_degraded():
    assert assess({"requests_per_second": 10, "errors_per_second": 1, "p95_seconds": 0.1})["status"] == "degraded"


def test_healthy_sample():
    assert assess({"requests_per_second": 10, "errors_per_second": 0, "p95_seconds": 0.1})["status"] == "healthy_sample"

def test_config(monkeypatch):
    import pytest
    from agents.production import Settings, queries
    monkeypatch.setenv("FACTORY_NAMESPACE", "test-namespace")
    monkeypatch.setenv("FACTORY_PROMETHEUS_URL", "http://127.0.0.1:9091")
    monkeypatch.setenv("FACTORY_P95_THRESHOLD", "0.1")
    config = Settings.from_env()
    assert 'namespace="test-namespace"' in queries(config)["p95_seconds"]
    assert assess({"requests_per_second": 10, "errors_per_second": 0, "p95_seconds": 0.2}, config)["status"] == "degraded"
    for url in ("http://example.com:9090", "http://127.0.0.1:9090/other"):
        with pytest.raises(ValueError):
            Settings(prometheus=url)
