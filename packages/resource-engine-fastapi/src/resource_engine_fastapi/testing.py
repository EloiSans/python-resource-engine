"""Contract tests of the HTTP API against its own OpenAPI document, with
Schemathesis: every operation, with requests drawn from the document, must
answer as the document says (documented status codes and bodies, no 5xx,
valid requests accepted). A request refused because it names a record that
doesn't exist (RE-E108) counts as well formed, like a 404, and one whose
idempotency key was used for another request (RE-E107) like a 409.

``ApiChecks(factory)`` lists the operations (``operations()``, labels such as
``GET /invoices``) and checks one (``check(label)``: ``ok`` or the first
problem found, with the request that shows it). ``factory`` builds the app to
test: an ASGI app, or ``(app, headers)`` with the headers each request
carries (a test credential). Use an app for tests: an in-memory database and
a test authenticator. Each check gets a fresh app, started and stopped.

The runs are deterministic (a fixed seed, and none of the literals
Schemathesis would otherwise borrow from the app's code), so a generated test (``resource-engine qa
generate``, kind ``api``) gives the same answer every time. Requires
``schemathesis`` (the ``testing`` extra). See docs/qa.md.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import socket
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any

from resource_engine.errors import IdempotencyKeyReused, ReferenceNotFound

#: A factory of the app to test: the app, or ``(app, headers)``.
AppFactory = Callable[[], Any]

_STATUS = re.compile(r"^\[(\d{3})\]")
REFERENCE_NOT_FOUND = ReferenceNotFound.code
KEY_REUSED = IdempotencyKeyReused.code


__all__ = ["ApiChecks", "AppFactory", "PactVerification", "verify_pacts"]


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


def _classify_call_outcome(context: Any, case: Any, response: Any) -> Any:
    """Two 422s are about the server's state, not the request: the document
    says which requests are valid, not which records exist or which keys were
    used. A request that names a record that doesn't exist (RE-E108) counts
    as a 404 would (unreachable), and an idempotency key already used for
    another request (RE-E107, the status the IETF draft gives it) as a 409
    (conflict)."""
    from schemathesis.core.transport import CallOutcome

    if response.status_code != 422:
        return None
    try:
        code = response.json()["error"]["code"]
    except Exception:
        return None
    if code == REFERENCE_NOT_FOUND:
        return CallOutcome.UNREACHABLE
    return CallOutcome.CONFLICT if code == KEY_REUSED else None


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

        schema = schemathesis.openapi.from_asgi(self.openapi, app)
        # Schemathesis also draws literals found in the app's code, so the
        # requests, and the answers, would change with unrelated code (a version
        # string): only the document and the fixed seed decide them here.
        analysis = getattr(schema.config, "analysis", None)
        if analysis is not None:
            analysis.constants.enabled = False
        schema.hook("classify_call_outcome")(_classify_call_outcome)
        return schema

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


# ------------------------------------------------------------------ Pact


class PactVerification:
    """Consumers' contracts (Pact files) checked against the app, as provider.

    Each interaction is replayed against a fresh app served on a local port
    (uvicorn), after its provider state is set up:

    - ``"<resource> <id> exists"``: a record of the resource created from the
      samples (``Lifecycle.record``), which must get that id; the contracts of
      ``resource_engine_http.testing.PactContract`` use these.
    - any other state: ``states[name]``, a coroutine function given the app's
      manager.

    The app is ``factory()``: an ASGI app, or ``(app, headers)`` with the headers
    each request carries. Its manager is ``app.state.manager`` (set by
    ``mount_resources``). Pact's anonymous usage statistics are off unless
    ``PACT_DO_NOT_TRACK`` is already set. Requires the ``pact`` extra.

    Args:
        sources: Pact files, or directories of them.
        provider: The provider's name in the files: only its contracts.
        samples, tenant: As for ``Lifecycle``: the data and tenant of the
            records the states create.
        states: Other provider states: name → ``async (manager) -> None``.
    """

    def __init__(
        self,
        factory: AppFactory,
        sources: Sequence[str | Path],
        *,
        provider: str,
        samples: Mapping[str, Mapping[str, Any]] | None = None,
        tenant: str | None = None,
        states: Mapping[str, Callable[[Any], Awaitable[None]]] | None = None,
    ) -> None:
        os.environ.setdefault("PACT_DO_NOT_TRACK", "true")
        import pact  # noqa: F401  (fail here, not in a check, when it's missing)

        self.factory = factory
        self.files = _pact_files(sources)
        self.provider = provider
        self.samples = samples
        self.tenant = tenant
        self.states = dict(states or {})

    def interactions(self) -> list[str]:
        """Every interaction of the provider's contracts: ``consumer: description``."""
        out = []
        for path in self.files:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("provider", {}).get("name") != self.provider:
                continue
            consumer = data.get("consumer", {}).get("name", "?")
            out += [f"{consumer}: {i['description']}" for i in data.get("interactions", [])]
        return sorted(out)

    def check(self, label: str) -> str:
        """Replay one interaction against a fresh app: ``ok``, or what went wrong.
        Call it from synchronous code (or a thread)."""
        from pact import Verifier

        consumer, _, description = label.partition(": ")
        unknown = [
            name
            for name in self._states_of(consumer, description)
            if name not in self.states and not _EXISTS.match(name)
        ]
        if unknown:
            return f"no handler for the provider state {unknown[0]!r}: pass states="
        app, headers = _build(self.factory)
        problems: list[str] = []
        with _Served(app) as served:
            verifier = (
                Verifier(self.provider, host=served.host)
                .add_transport(url=served.url)
                .filter_consumers(consumer)
                .filter(f"^{re.escape(description)}$")
                .state_handler(partial(self._state, served, app, problems), teardown=False)
                .set_error_on_empty_pact()
            )
            if headers:
                verifier.add_custom_headers(headers)
            for path in self.files:
                verifier.add_source(str(path))
            try:
                with _output_silenced():  # the verifier prints its report: results has it
                    verifier.verify()
            except Exception:
                return problems[0] if problems else _pact_failure(verifier)
        return "ok"

    def _states_of(self, consumer: str, description: str) -> list[str]:
        """The provider states the interaction needs."""
        for path in self.files:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("consumer", {}).get("name") != consumer:
                continue
            for interaction in data.get("interactions", []):
                if interaction.get("description") == description:
                    return [s.get("name", "") for s in interaction.get("providerStates", [])]
        return []

    def _state(
        self,
        served: _Served,
        app: Any,
        problems: list[str],
        state: str,
        action: str,
        parameters: Any,
    ) -> None:
        """Set up a provider state on the app's event loop. A failure is kept in
        ``problems`` rather than raised: the verifier retries a failing handler
        for minutes, while the interaction then fails at once."""
        if action != "setup" or not state:
            return
        try:
            self._set_up(served, app, state)
        except Exception as exc:
            problems.append(f"provider state {state!r}: {type(exc).__name__}: {exc}")

    def _set_up(self, served: _Served, app: Any, state: str) -> None:
        manager = getattr(app.state, "manager", None)
        if manager is None:
            raise LookupError("app.state.manager is not set: mount_resources sets it")
        if state in self.states:
            served.call(self.states[state](manager))
            return
        match = _EXISTS.match(state)
        if match is None:
            raise LookupError(f"no handler for the provider state {state!r}: pass states=")
        resource, wanted = match.groups()
        from resource_engine.testing import Lifecycle

        lifecycle = Lifecycle(manager.registry, samples=self.samples, tenant=self.tenant or "qa")
        record = served.call(lifecycle.record(manager, resource))
        got = getattr(record, manager.registry.get(resource).id_field, None)
        if got is None and isinstance(record, Mapping):
            got = record.get(manager.registry.get(resource).id_field)
        if str(got) != wanted:
            raise LookupError(
                f"{state!r}: the record created got id {got}; set the state up yourself (states=)"
            )


def verify_pacts(
    factory: AppFactory, sources: Sequence[str | Path], *, provider: str, **options: Any
) -> dict[str, str]:
    """Every interaction of the provider's contracts in ``sources`` → ``ok`` or
    what went wrong (``PactVerification``)."""
    verification = PactVerification(factory, sources, provider=provider, **options)
    return {label: verification.check(label) for label in verification.interactions()}


_EXISTS = re.compile(r"^(\S+) (\S+) exists$")


@contextmanager
def _output_silenced() -> Iterator[None]:
    """File descriptors 1 and 2 to /dev/null: what the verifier's native code
    and its state server print doesn't show (its results say it all)."""
    sys.stdout.flush()
    sys.stderr.flush()
    saved = [os.dup(1), os.dup(2)]
    try:
        with open(os.devnull, "wb") as null:
            os.dup2(null.fileno(), 1)
            os.dup2(null.fileno(), 2)
            yield
    finally:
        for fd, copy in zip((1, 2), saved, strict=True):
            os.dup2(copy, fd)
            os.close(copy)


def _pact_files(sources: Sequence[str | Path]) -> list[Path]:
    files: list[Path] = []
    for source in map(Path, sources):
        files += sorted(source.glob("*.json")) if source.is_dir() else [source]
    return files


def _pact_failure(verifier: Any) -> str:
    """One line: the mismatches the verifier reported."""
    try:
        results = verifier.results
    except Exception:
        results = None
    errors = (results or {}).get("errors") or []
    if not errors:
        return "the interaction does not hold (no details from the verifier)"
    parts = []
    for error in errors:
        detail = error.get("mismatch") or error
        text = json.dumps(detail, ensure_ascii=True, sort_keys=True)
        parts.append(text)
    return " | ".join(parts)[:600]


class _Served:
    """The app on a free local port (uvicorn, its own thread and event loop)."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.host = "127.0.0.1"
        with socket.socket() as probe:
            probe.bind((self.host, 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://{self.host}:{self.port}"

    def __enter__(self) -> _Served:
        import uvicorn

        config = uvicorn.Config(self.app, host=self.host, port=self.port, log_level="error")
        self.server = uvicorn.Server(config)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self.loop.run_until_complete, args=(self.server.serve(),), daemon=True
        )
        self.thread.start()
        deadline = time.monotonic() + 30
        while not self.server.started:
            if not self.thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("the app did not start")
            time.sleep(0.02)
        return self

    def call(self, coroutine: Awaitable[Any]) -> Any:
        """Run ``coroutine`` on the app's event loop; its result."""
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout=60)  # type: ignore[arg-type]

    def __exit__(self, *exc: object) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=30)
        self.loop.close()
