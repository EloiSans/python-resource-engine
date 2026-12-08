"""Google BigQuery as a ``QueryEngine`` for data-lake view resources, over the
BigQuery REST API (extra ``bigquery``).

```python
from resource_engine.querying import QueryEngineStore
from resource_engine_gcp import BigQueryEngine

bigquery = BigQueryEngine(http, project="acme", token=gcs_token(), maximum_bytes_billed=10 * 2**30)
```

It runs the SQL the ``Compiler`` writes, with its ``?`` values as typed
positional query parameters. Results come back with their types (decimals,
dates, timestamps).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, override

import httpx
from resource_engine.calls import outgoing_call
from resource_engine.errors import RemoteCallFailed
from resource_engine.querying import BIGQUERY, QueryEngine


def _bigquery_parameter(value: Any) -> dict[str, Any]:
    if value is None:
        kind, text = "STRING", None
    elif isinstance(value, bool):
        kind, text = "BOOL", "true" if value else "false"
    elif isinstance(value, int):
        kind, text = "INT64", str(value)
    elif isinstance(value, float):
        kind, text = "FLOAT64", repr(value)
    elif isinstance(value, Decimal):
        kind, text = "NUMERIC", str(value)
    elif isinstance(value, datetime):
        moment = value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
        kind, text = "TIMESTAMP", moment.isoformat()
    elif isinstance(value, date):
        kind, text = "DATE", value.isoformat()
    else:
        kind, text = "STRING", str(value.value if hasattr(value, "value") else value)
    return {"parameterType": {"type": kind}, "parameterValue": {"value": text}}


def _bigquery_value(value: Any, field: dict[str, Any]) -> Any:
    if value is None:
        return None
    kind = field.get("type")
    if field.get("mode") == "REPEATED":
        return [_bigquery_value(v["v"], {**field, "mode": "NULLABLE"}) for v in value]
    if kind in ("INTEGER", "INT64"):
        return int(value)
    if kind in ("FLOAT", "FLOAT64"):
        return float(value)
    if kind in ("NUMERIC", "BIGNUMERIC"):
        return Decimal(value)
    if kind in ("BOOLEAN", "BOOL"):
        return value == "true"
    if kind == "DATE":
        return date.fromisoformat(value)
    if kind == "TIMESTAMP":
        return datetime.fromtimestamp(float(value), UTC)
    if kind == "DATETIME":
        return datetime.fromisoformat(value)
    return value


class BigQueryEngine(QueryEngine):
    """``QueryEngine`` over the BigQuery REST API (``jobs.query``).

    Args:
        client: Caller-owned ``httpx.AsyncClient``.
        project: The billing project.
        token: Async function returning a bearer token (``gcs_token()`` with
            the BigQuery scope); ``None`` for an emulator.
        location: The datasets' location (``EU``).
        maximum_bytes_billed: Queries that would bill more fail instead.
        timeout: Seconds to wait for the results.
        url: The API.
    """

    dialect = BIGQUERY
    service = "bigquery"

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        project: str,
        token: Callable[[], Awaitable[str | None]] | None = None,
        location: str | None = None,
        maximum_bytes_billed: int | None = None,
        timeout: float = 60.0,
        url: str = "https://bigquery.googleapis.com",
    ) -> None:
        self.client = client
        self.project = project
        self.token = token
        self.location = location
        self.maximum_bytes_billed = maximum_bytes_billed
        self.timeout = timeout
        self.url = url.rstrip("/") + f"/bigquery/v2/projects/{project}"

    async def _headers(self) -> dict[str, str]:
        token = await self.token() if self.token else None
        return {"Authorization": f"Bearer {token}"} if token else {}

    def request(self, sql: str, params: Sequence[Any]) -> dict[str, Any]:
        """The ``jobs.query`` request body, with ``params`` as positional query parameters."""
        body: dict[str, Any] = {
            "query": sql,
            "useLegacySql": False,
            "parameterMode": "POSITIONAL",
            "queryParameters": [_bigquery_parameter(p) for p in params],
            "timeoutMs": int(self.timeout * 1000),
        }
        if self.location:
            body["location"] = self.location
        if self.maximum_bytes_billed:
            body["maximumBytesBilled"] = str(self.maximum_bytes_billed)
        return body

    @override
    async def query(self, sql: str, params: Sequence[Any]) -> list[dict[str, Any]]:
        deadline = time.monotonic() + self.timeout
        try:
            async with outgoing_call(self.service, "query", method="POST", url=self.url) as call:
                response = await self.client.post(
                    f"{self.url}/queries",
                    json=self.request(sql, params),
                    headers=await self._headers(),
                )
                call.status = response.status_code
                result = self._checked(response)
                job = result.get("jobReference", {})
                while not result.get("jobComplete", False):
                    if time.monotonic() > deadline:
                        raise RemoteCallFailed(
                            f"BigQuery query took longer than {self.timeout}s",
                            service=self.service,
                            operation="query",
                        )
                    await asyncio.sleep(0.5)
                    response = await self.client.get(
                        f"{self.url}/queries/{job.get('jobId')}",
                        params={"location": job.get("location") or self.location or ""},
                        headers=await self._headers(),
                    )
                    result = self._checked(response)
        except httpx.HTTPError as exc:
            raise RemoteCallFailed(
                f"BigQuery failed: {exc}", service=self.service, operation="query"
            ) from exc
        fields = result.get("schema", {}).get("fields", [])
        return [
            {
                f["name"]: _bigquery_value(cell.get("v"), f)
                for f, cell in zip(fields, row["f"], strict=True)
            }
            for row in result.get("rows", [])
        ]

    def _checked(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code >= 400:
            try:
                message = response.json().get("error", {}).get("message", response.text)
            except ValueError:
                message = response.text
            raise RemoteCallFailed(
                f"BigQuery: {message}",
                service=self.service,
                operation="query",
                status=response.status_code,
                body=message,
            )
        result: dict[str, Any] = response.json()
        return result


__all__ = ["BigQueryEngine"]
