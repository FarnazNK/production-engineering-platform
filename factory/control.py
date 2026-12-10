"""Authenticated service registration with a bounded connection pool."""
from contextlib import asynccontextmanager
import hmac
import os
from typing import Annotated

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints
from factory.idempotency import IdempotencyConflict, register_service


@asynccontextmanager
async def lifespan(app):
    dsn = os.getenv("FACTORY_DATABASE_URL")
    app.state.pool = None
    if dsn:
        app.state.pool = ConnectionPool(
            dsn, min_size=1, max_size=8, timeout=3, max_waiting=16,
            kwargs={"connect_timeout": 3, "options": "-c statement_timeout=3000 -c lock_timeout=3000"},
            check=ConnectionPool.check_connection, open=False,
        )
        app.state.pool.open()
    try:
        yield
    finally:
        if app.state.pool is not None:
            app.state.pool.close()


app = FastAPI(title="Factory Control Plane", version="1.0", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$", max_length=63)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=16, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


class Registration(BaseModel):
    name: Name
    owner: Name


def authorize(authorization: Annotated[str | None, Header()] = None):
    expected = os.getenv("FACTORY_CONTROL_TOKEN")
    if not expected or len(expected) < 32:
        raise HTTPException(503, "Control plane credentials not configured")
    if not hmac.compare_digest((authorization or "").encode(), ("Bearer " + expected).encode()):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})
    return "local-operator"


def get_pool(request: Request):
    pool = getattr(request.app.state, "pool", None)
    if pool is None:
        raise HTTPException(503, "Database not configured")
    return pool


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/readyz")
def readiness(request: Request):
    pool = getattr(request.app.state, "pool", None)
    if pool is None or len(os.getenv("FACTORY_CONTROL_TOKEN", "")) < 32:
        raise HTTPException(503, "Not ready")
    try:
        with pool.connection(timeout=2) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT expires_at FROM idempotency_keys LIMIT 0")
                cursor.execute("SELECT id FROM services LIMIT 0")
    except (psycopg.Error, PoolTimeout):
        raise HTTPException(503, "Not ready") from None
    return {"status": "ready"}


@app.post("/api/v1/services", status_code=201)
def create_service(payload: Registration, response: Response, key: Key,
                   principal: str = Depends(authorize), pool=Depends(get_pool)):
    try:
        with pool.connection() as connection:
            result, replayed = register_service(connection, principal=principal, key=key,
                                                name=payload.name, owner=payload.owner)
    except IdempotencyConflict:
        raise HTTPException(409, "Idempotency key conflicts with an earlier request") from None
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Service name already registered") from None
    except (psycopg.Error, PoolTimeout):
        raise HTTPException(503, "Database operation unavailable") from None
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return result
