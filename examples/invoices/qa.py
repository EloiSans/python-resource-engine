"""The app the generated API contract test runs against (``[tool.resource-engine.qa]
api``): an in-memory database and development tokens.

The caller is an ``acme`` user who issues, approves and reads invoices, so the
resources' operations run for real. The administration endpoints (``/authz/...``,
API keys) answer it 403, which the document declares: for them the test checks
only that much. An administrator would not do better here: it is cross-tenant,
so each write would need a ``tenant`` the generated requests don't know."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from invoices.app import create_app
from invoices.devtokens import Tokens


def api_app() -> tuple[Any, dict[str, str]]:
    """A fresh app and the headers of an ``acme`` issuer, approver and accountant."""
    tokens = Tokens()
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    app = create_app(engine, authenticator=tokens.authenticator())
    return app, tokens.headers("qa", ["issuer", "approver", "accountant"], "acme")
