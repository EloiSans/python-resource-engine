"""BigQueryEngine against a fake API."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest
from resource_engine_gcp import BigQueryEngine


async def test_bigquery_parameters_and_typed_rows():
    seen = []

    def handler(request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(
                200, json={"jobComplete": False, "jobReference": {"jobId": "j1", "location": "EU"}}
            )
        return httpx.Response(200, json={
            "jobComplete": True,
            "schema": {"fields": [
                {"name": "id", "type": "INTEGER"}, {"name": "amount", "type": "NUMERIC"},
                {"name": "day", "type": "DATE"},
                {"name": "tags", "type": "STRING", "mode": "REPEATED"},
            ]},
            "rows": [{"f": [{"v": "1"}, {"v": "10.50"}, {"v": "2026-01-01"}, {"v": [{"v": "a"}]}]}],
        })  # fmt: skip

    engine = BigQueryEngine(
        httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        project="acme",
        maximum_bytes_billed=10**9,
    )
    rows = await engine.query("SELECT 1 FROM `d.t` WHERE x = ? AND y = ?", ["EU", Decimal("1.5")])
    assert rows == [{"id": 1, "amount": Decimal("10.50"), "day": date(2026, 1, 1), "tags": ["a"]}]
    body = json.loads(seen[0].content)
    assert body["parameterMode"] == "POSITIONAL" and body["maximumBytesBilled"] == "1000000000"
    assert body["queryParameters"][1] == {
        "parameterType": {"type": "NUMERIC"}, "parameterValue": {"value": "1.5"},
    }  # fmt: skip
    assert seen[1].url.path.endswith("/queries/j1")

    from resource_engine.errors import RemoteCallFailed

    failing = BigQueryEngine(
        httpx.AsyncClient(transport=httpx.MockTransport(
            lambda r: httpx.Response(400, json={"error": {"message": "bytes billed exceeded"}}))),
        project="acme",
    )  # fmt: skip
    with pytest.raises(RemoteCallFailed, match="bytes billed"):
        await failing.query("SELECT 1", [])
