"""The OpenAPI document describes the answers and the values the API takes
(the invoices example): error responses, and patterns for ``order_by``,
``expand``, ``If-Match`` and ``in`` / ``nin`` lists. Each pattern matches
only values the API accepts."""

from __future__ import annotations

import re
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from invoices.app import create_app
from invoices.devtokens import Tokens
from resource_engine_fastapi.router import _list_pattern, _up_to
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

METHODS = ("get", "put", "post", "delete", "patch")


@pytest.fixture
def client():
    tokens = Tokens()
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    app = create_app(engine, authenticator=tokens.authenticator())
    with TestClient(app) as c:
        c.headers.update(tokens.headers("eli", ["issuer", "approver"], "acme"))
        yield c


@pytest.fixture
def document(client):
    return client.app.openapi()


def _pattern(document, path, name, method="get"):
    for parameter in document["paths"][path][method]["parameters"]:
        if parameter["name"] == name:
            return re.compile(parameter["schema"]["pattern"])
    raise AssertionError(f"no {name} on {method} {path}")


def test_every_operation_documents_the_error_body(document):
    error = {"$ref": "#/components/schemas/ErrorResponse"}
    for path, item in document["paths"].items():
        for method in METHODS:
            if method not in item:
                continue
            responses = item[method]["responses"]
            assert responses["default"]["content"]["application/json"]["schema"] == error, path
            if "422" in responses:
                assert responses["422"]["content"]["application/json"]["schema"] == error
    schemas = document["components"]["schemas"]
    assert schemas["ErrorResponse"]["required"] == ["error"]
    assert schemas["Error"]["required"] == ["code", "message"]
    assert "HTTPValidationError" not in schemas  # never sent: the handlers answer the envelope


def test_an_error_answer_matches_the_documented_body(client):
    body = client.get("/invoices/99").json()
    assert set(body) == {"error"} and {"code", "message"} <= set(body["error"])


def test_order_by_takes_the_sortable_fields(client, document):
    pattern = _pattern(document, "/invoices", "order_by")
    assert pattern.match("amount,-issue_date") and pattern.match("-id")
    assert not pattern.match("notes") and not pattern.match("amount,")
    assert client.get("/invoices", params={"order_by": "amount,-issue_date"}).status_code == 200
    assert client.get("/invoices", params={"order_by": "notes"}).status_code == 400  # as before


def test_expand_takes_the_relations_nested_with_their_page_sizes(client, document):
    pattern = _pattern(document, "/invoices", "expand")
    accepted = ["customer_record", "customer_record.invoices:100", "payments:1,customer_record"]
    for value in accepted:
        assert pattern.match(value), value
        assert client.get("/invoices", params={"expand": value}).status_code == 200, value
    for value in ["customer_record:5", "customer_record.invoices:101", "notes", "payments:0"]:
        assert not pattern.match(value), value
        assert client.get("/invoices", params={"expand": value}).status_code == 400, value


def test_if_match_takes_a_version_etag(document):
    pattern = _pattern(document, "/invoices/{entity_id}", "If-Match", "patch")
    assert pattern.match('"3"') and pattern.match('W/"12"') and pattern.match("*")
    assert not pattern.match("3") and not pattern.match('"x"')


def test_in_lists_take_values_of_the_field_type(client, document):
    pattern = _pattern(document, "/invoice_payments", "invoice_id[in]")
    assert pattern.match("1,22,-3") and not pattern.match("1.5") and not pattern.match("1,")
    assert not pattern.match("1" * 19)  # past 64 bits: the database would refuse it
    r = client.get("/invoice_payments", params={"invoice_id[in]": "1,22"})
    assert r.status_code == 200
    assert client.get("/invoice_payments", params={"invoice_id[in]": "x"}).status_code == 400


@pytest.mark.parametrize(
    ("annotation", "good", "bad"),
    [
        (str, "a,b c,", None),
        (int | None, "1,-2", "1.5"),
        (float, "1.5,2", "1e3"),
        (bool, "true,false", "yes"),
        (date, "2026-02-28,2026-12-01", "2026-02-30"),
        (UUID, "123e4567-e89b-12d3-a456-426614174000", "123"),
    ],
)
def test_list_patterns_by_type(annotation, good, bad):
    pattern = re.compile(_list_pattern(annotation))
    assert pattern.match(good)
    if bad is not None:
        assert not pattern.match(bad)


@pytest.mark.parametrize("limit", [1, 9, 10, 57, 100, 250, 1000])
def test_up_to_matches_exactly_one_to_the_limit(limit):
    pattern = re.compile(f"^{_up_to(limit)}$")
    assert [n for n in range(limit + 50) if pattern.match(str(n))] == list(range(1, limit + 1))
    assert not pattern.match("01")
