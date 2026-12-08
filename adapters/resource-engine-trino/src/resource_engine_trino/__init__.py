"""Trino as a ``QueryEngine`` for data-lake view resources, over Trino's REST
protocol: Trino, Presto and Starburst.

```python
from resource_engine.querying import QueryEngineStore
from resource_engine_trino import TrinoEngine

trino = TrinoEngine(http, "https://trino:8443", user="invoices", catalog="lake",
                    max_scan_bytes=50 * 2**30)
```

It runs the SQL the ``Compiler`` writes, with its ``?`` values as parameters
(``EXECUTE IMMEDIATE ... USING``). Results come back with their types
(decimals, dates, timestamps).
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, override

import httpx
from resource_engine.calls import outgoing_call
from resource_engine.errors import RemoteCallFailed
from resource_engine.querying import TRINO, QueryEngine


def trino_literal(value: Any) -> str:
    """A value as a Trino SQL literal (for ``EXECUTE IMMEDIATE ... USING``)."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, Decimal):
        return f"DECIMAL '{value}'"
    if isinstance(value, datetime):
        moment = value.astimezone(UTC) if value.tzinfo else value
        text = moment.strftime("%Y-%m-%d %H:%M:%S.%f")
        return f"TIMESTAMP '{text} UTC'" if value.tzinfo else f"TIMESTAMP '{text}'"
    if isinstance(value, date):
        return f"DATE '{value.isoformat()}'"
    text = str(value.value if hasattr(value, "value") else value)
    return "'" + text.replace("'", "''") + "'"


def _trino_value(value: Any, kind: str) -> Any:
    if value is None:
        return None
    base = kind.split("(")[0]
    if base == "decimal":
        return Decimal(str(value))
    if base == "date":
        return date.fromisoformat(value)
    if base.startswith("timestamp"):
        text = str(value)
        if text.endswith(" UTC"):
            return datetime.fromisoformat(text[:-4]).replace(tzinfo=UTC)
        return datetime.fromisoformat(text)
    return value


class TrinoEngine(QueryEngine):
    """``QueryEngine`` over Trino's REST protocol (``/v1/statement``).

    Args:
        client: Caller-owned ``httpx.AsyncClient`` (TLS, authentication).
        url: The coordinator.
        user: ``X-Trino-User``.
        catalog / schema: Defaults for unqualified table names.
        max_scan_bytes: Session limit ``query_max_scan_physical_bytes``.
        timeout: Seconds before the query is cancelled.
    """

    dialect = TRINO
    service = "trino"

    def __init__(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        user: str = "resource-engine",
        catalog: str | None = None,
        schema: str | None = None,
        max_scan_bytes: int | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.client = client
        self.url = url.rstrip("/")
        self.headers = {"X-Trino-User": user}
        if catalog:
            self.headers["X-Trino-Catalog"] = catalog
        if schema:
            self.headers["X-Trino-Schema"] = schema
        session = [f"query_max_execution_time={int(timeout)}s"]
        if max_scan_bytes:
            session.append(f"query_max_scan_physical_bytes={int(max_scan_bytes)}B")
        self.headers["X-Trino-Session"] = ",".join(session)
        self.timeout = timeout

    def statement(self, sql: str, params: Sequence[Any]) -> str:
        """``sql`` with ``params`` inlined as SQL literals (Trino takes no separate parameters)."""
        if not params:
            return sql
        quoted = sql.replace("'", "''")
        return f"EXECUTE IMMEDIATE '{quoted}' USING " + ", ".join(trino_literal(p) for p in params)

    @override
    async def query(self, sql: str, params: Sequence[Any]) -> list[dict[str, Any]]:
        deadline = time.monotonic() + self.timeout
        statement = self.statement(sql, params)
        try:
            async with outgoing_call(self.service, "query", method="POST", url=self.url) as call:
                response = await self.client.post(
                    f"{self.url}/v1/statement", content=statement, headers=self.headers
                )
                call.status = response.status_code
                response.raise_for_status()
                result = response.json()
                columns: list[dict[str, Any]] = []
                rows: list[dict[str, Any]] = []
                while True:
                    if result.get("error"):
                        error = result["error"]
                        raise RemoteCallFailed(
                            f"Trino: {error.get('message')}",
                            service=self.service,
                            operation="query",
                            body=error.get("errorName"),
                        )
                    columns = result.get("columns") or columns
                    for values in result.get("data") or []:
                        rows.append(
                            {
                                c["name"]: _trino_value(v, c.get("type", ""))
                                for c, v in zip(columns, values, strict=True)
                            }
                        )
                    following = result.get("nextUri")
                    if not following:
                        return rows
                    if time.monotonic() > deadline:
                        await self.client.delete(following, headers=self.headers)
                        raise RemoteCallFailed(
                            f"Trino query took longer than {self.timeout}s",
                            service=self.service,
                            operation="query",
                        )
                    page = await self.client.get(following, headers=self.headers)
                    page.raise_for_status()
                    result = page.json()
        except httpx.HTTPError as exc:
            raise RemoteCallFailed(
                f"Trino failed: {exc}", service=self.service, operation="query"
            ) from exc


__all__ = ["TrinoEngine", "trino_literal"]
