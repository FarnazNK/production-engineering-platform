"""Stateless reference service with request-level metrics."""
from contextlib import asynccontextmanager
import os
import signal
import threading
import time

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest


def create_app() -> FastAPI:
    def drain(*_):
        app.state.ready = False

    @asynccontextmanager
    async def lifespan(app):
        # Uvicorn owns SIGTERM. Kubernetes sends USR1 before the grace wait.
        install_signal = hasattr(signal, "SIGUSR1") and threading.current_thread() is threading.main_thread()
        if install_signal:
            previous = signal.signal(signal.SIGUSR1, drain)
        app.state.ready = True
        try:
            yield
        finally:
            drain()
            if install_signal:
                signal.signal(signal.SIGUSR1, previous)

    app = FastAPI(title="Production Engineering Platform", version="0.1.0", lifespan=lifespan)
    app.state.ready = False
    app.state.drain = drain
    registry = CollectorRegistry()
    label_names = ["route", "status"]
    requests = Counter(
        "factory_requests_total", "Completed application requests", label_names, registry=registry
    )
    errors = Counter(
        "factory_errors_total", "Application HTTP 5xx responses or exceptions", label_names, registry=registry
    )
    latency = Histogram(
        "factory_request_duration_seconds",
        "Application request latency",
        label_names,
        buckets=(0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10),
        registry=registry,
    )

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
            route = getattr(request.scope.get("route"), "path", "unmatched")
            labels = {"route": route, "status": str(status)}
            requests.labels(**labels).inc()
            errors.labels(**labels).inc(int(status >= 500))
            latency.labels(**labels).observe(elapsed)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def readiness(request: Request):
        if not request.app.state.ready:
            return Response(status_code=503)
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
            headers={
                "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(registry), headers={"Content-Type": CONTENT_TYPE_LATEST})

    return app


app = create_app()
