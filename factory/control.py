"""Authenticated, versioned service registration API for the local control plane."""
import hmac
import os
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, StringConstraints

from factory.idempotency import IdempotencyConflict, register_service

app = FastAPI(title="Factory Control Plane", version="1.0", docs_url=None, redoc_url=None, openapi_url=None)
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


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/api/v1/services", status_code=201)
def create_service(payload: Registration, response: Response, key: Key, principal: str = Depends(authorize)):
    dsn = os.getenv("FACTORY_DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "Database not configured")
    try:
        with psycopg.connect(dsn, connect_timeout=5, options="-c statement_timeout=5000 -c lock_timeout=5000") as connection:
            result, replayed = register_service(connection, principal=principal, key=key, name=payload.name, owner=payload.owner)
    except IdempotencyConflict:
        raise HTTPException(409, "Idempotency key conflicts with an earlier request") from None
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Service name already registered") from None
    except psycopg.Error:
        raise HTTPException(503, "Database operation unavailable") from None
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return result
