"""ApiChecks: requests refused for the server's state (a record that doesn't
exist, an idempotency key already used) are well formed."""

from __future__ import annotations

import pytest

pytest.importorskip("schemathesis")

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from resource_engine_fastapi.testing import ApiChecks

PROBLEM = {"422": {"content": {"application/json": {"schema": {"type": "object"}}}}}


class Body(BaseModel):
    owner: str


def build() -> FastAPI:
    app = FastAPI()

    @app.post("/missing", responses=PROBLEM)  # type: ignore[arg-type]
    def missing(body: Body) -> JSONResponse:
        # whatever the owner, it doesn't exist: the document can't say which do
        return JSONResponse(
            {"error": {"code": "RE-E108", "title": "no such owner"}}, status_code=422
        )

    @app.post("/refused", responses=PROBLEM)  # type: ignore[arg-type]
    def refused(body: Body) -> JSONResponse:
        return JSONResponse({"error": {"code": "RE-E101", "title": "invalid"}}, status_code=422)

    @app.post("/reused", responses=PROBLEM)  # type: ignore[arg-type]
    def reused(body: Body) -> JSONResponse:
        return JSONResponse({"error": {"code": "RE-E107", "title": "key reused"}}, status_code=422)

    return app


def test_refusals_for_the_state_are_not_rejected_requests():
    checks = ApiChecks(build, examples=5)
    assert checks.check("POST /missing") == "ok"
    assert checks.check("POST /reused") == "ok"
    assert checks.check("POST /refused").startswith("ST202 Schema-valid request rejected")
