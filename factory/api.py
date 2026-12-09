"""Stateless reference service with request-level metrics."""
import os
import time

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest


def create_app() -> FastAPI:
    app = FastAPI(title="Production Engineering Platform", version="0.1.0")
    registry = CollectorRegistry()
    requests = Counter("factory_requests_total", "Completed application requests", registry=registry)
    errors = Counter("factory_errors_total", "Application HTTP 5xx responses or exceptions", registry=registry)
    slow = Counter("factory_slow_requests_total", "Application requests slower than 500ms", registry=registry)
    latency = Histogram("factory_request_duration_seconds", "Application request latency", registry=registry)

    @app.middleware("http")
    async def measure(request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            requests.inc()
            if status >= 500:
                errors.inc()
            if elapsed > 0.5:
                slow.inc()
            latency.observe(elapsed)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def readiness():
        return {"status": "ready"}

    @app.get("/api/ping", include_in_schema=False)
    @app.get("/api/v1/ping")
    def ping():
        return {"status": "ok", "version": os.getenv("APP_VERSION", "dev")}

    @app.get("/ui", response_class=HTMLResponse, include_in_schema=False)
    def ui():
        return HTMLResponse(
            """<!doctype html><html lang="en"><head><meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <title>Production Engineering Platform</title></head>
            <body><main><h1>Production Engineering Platform</h1>
            <p data-testid="service-status"><span>Operational</span></p>
            <p>Reference workload is responding. This does not indicate cluster-wide health.</p>
            </main></body></html>""",
            headers={"Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(registry), headers={"Content-Type": CONTENT_TYPE_LATEST})

    return app


app = create_app()
