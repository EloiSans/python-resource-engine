"""Contract tests of the HTTP API against its own OpenAPI document, with
Schemathesis: every operation, with requests drawn from the document, must
answer as the document says (documented status codes and bodies, no 5xx,
valid requests accepted).

``ApiChecks(factory)`` lists the operations (``operations()``, labels such as
``GET /invoices``) and checks one (``check(label)``: ``ok`` or the first
problem found, with the request that shows it). ``factory`` builds the app to
test: an ASGI app, or ``(app, headers)`` with the headers each request
carries (a test credential). Use an app for tests: an in-memory database and
a test authenticator. Each check gets a fresh app, started and stopped.

The runs are deterministic, so a generated test (``resource-engine qa
generate``, kind ``api``) gives the same answer every time. Requires
``schemathesis`` (the ``testing`` extra). See docs/qa.md.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

#: A factory of the app to test: the app, or ``(app, headers)``.
AppFactory = Callable[[], Any]

_STATUS = re.compile(r"^\[(\d{3})\]")


def _build(factory: AppFactory) -> tuple[Any, dict[str, str]]:
    built = factory()
    if isinstance(built, tuple):
        app, headers = built
        return app, dict(headers or {})
    return built, {}


def _finding(exc: BaseException) -> str:
    """One line: the first failure's title, the status and the request."""
    text = str(exc)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = next((line[2:] for line in lines if line.startswith("- ")), None)
    if title is None:
        first = lines[0] if lines else ""
        return f"{type(exc).__name__}: {first}"[:300]
    status = next((m.group(1) for line in lines if (m := _STATUS.match(line))), None)
    curl = next((line for line in lines if line.startswith("curl ")), "")
    parts = [title, f"answered {status}" if status else "", curl]
    return " | ".join(p for p in parts if p)[:600]


class ApiChecks:
    """The operations of an app's OpenAPI document, checked with Schemathesis.

    Args:
        factory: Builds the app to test (see the module).
        examples: Requests drawn for each operation.
        openapi: The path of the OpenAPI document in the app.
    """

    def __init__(
        self, factory: AppFactory, *, examples: int = 5, openapi: str = "/openapi.json"
    ) -> None:
        import schemathesis  # noqa: F401  (fail here, not in a check, when it's missing)

        self.factory = factory
        self.examples = examples
        self.openapi = openapi

    def _schema(self, app: Any) -> Any:
        import schemathesis

        return schemathesis.openapi.from_asgi(self.openapi, app)

    def operations(self) -> list[str]:
        """Every operation of the document: ``METHOD /path``."""
        from schemathesis.python.asgi import shutdown_lifespans

        app, _ = _build(self.factory)
        try:
            # an operation the document describes wrongly raises here: fix it first
            return [result.ok().label for result in self._schema(app).get_all_operations()]
        finally:
            shutdown_lifespans()

    def check(self, label: str) -> str:
        """Check the operation ``label``: ``ok``, or the first problem found.
        Runs its own event loop: call it from synchronous code (or a thread)."""
        from hypothesis import HealthCheck, Verbosity, given, settings
        from schemathesis.python.asgi import shutdown_lifespans

        app, headers = _build(self.factory)
        quiet = logging.getLogger("resource_engine")
        level = quiet.level
        quiet.setLevel(logging.CRITICAL)  # the failures are the answer
        try:
            operation = self._schema(app).find_operation_by_label(label)
            if operation is None:
                return f"no operation {label} in the document"

            @settings(
                max_examples=self.examples,
                derandomize=True,
                database=None,
                deadline=None,
                print_blob=False,
                report_multiple_bugs=False,
                verbosity=Verbosity.quiet,
                suppress_health_check=list(HealthCheck),
            )
            @given(operation.as_strategy())
            def holds(case: Any) -> None:
                case.call_and_validate(headers=headers)

            try:
                holds()
            except Exception as exc:
                return _finding(exc)
            return "ok"
        finally:
            quiet.setLevel(level)
            shutdown_lifespans()
