"""The OpenAPI document describes the answers and the values the API takes
(the invoices example): error responses, 64-bit bounds for integer filters,
and patterns for ``order_by``, ``expand``, ``If-Match``, ``Idempotency-Key``
and ``in`` / ``nin`` lists. Each pattern matches only values the API accepts."""

from __future__ import annotations

import json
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


def test_headers_are_never_null(document):
    # a header has no JSON null: a client sending that branch sends the text "null"
    for path, item in document["paths"].items():
        for method in METHODS:
            for parameter in item.get(method, {}).get("parameters", []):
                if parameter["in"] == "header":
                    assert "null" not in json.dumps(parameter["schema"]), (path, parameter)


def test_idempotency_key_takes_the_keys_the_engine_accepts(client, document):
    pattern = _pattern(document, "/customers", "Idempotency-Key", method="post")
    assert pattern.match("retry-1") and pattern.match("x" * 255)
    assert not pattern.match("clé")  # not ASCII: HTTP clients can't even send it
    for refused in ("", "a b", "x" * 256):  # the engine answers 422 RE-E101 to these
        assert not pattern.match(refused), refused
        headers = {"Idempotency-Key": refused}
        r = client.post("/customers", json={"name": "0", "tax_id": "000"}, headers=headers)
        assert r.status_code == 422 and r.json()["error"]["code"] == "RE-E101", refused
    headers = {"Idempotency-Key": "retry-1"}
    first = client.post("/customers", json={"name": "0", "tax_id": "000"}, headers=headers)
    again = client.post("/customers", json={"name": "0", "tax_id": "000"}, headers=headers)
    assert first.status_code == again.status_code == 201 and first.json() == again.json()


def test_in_lists_take_values_of_the_field_type(client, document):
    pattern = _pattern(document, "/invoice_payments", "invoice_id[in]")
    assert pattern.match("1,22,-3") and not pattern.match("1.5") and not pattern.match("1,")
    assert not pattern.match("1" * 19)  # past 64 bits: the database would refuse it
    r = client.get("/invoice_payments", params={"invoice_id[in]": "1,22"})
    assert r.status_code == 200
    assert client.get("/invoice_payments", params={"invoice_id[in]": "x"}).status_code == 400


def test_integer_filters_stay_within_64_bits(client, document):
    for path, item in document["paths"].items():
        for parameter in item.get("get", {}).get("parameters", []):
            schema = parameter["schema"]
            branches = [b for b in schema.get("anyOf", [schema]) if b.get("type") != "null"]
            if parameter["in"] == "query" and branches[0].get("type") == "integer":
                bounds = (branches[0].get("minimum"), branches[0].get("maximum"))
                if parameter["name"] not in ("offset", "limit"):
                    assert bounds == (-(2**63), 2**63 - 1), (path, parameter["name"])
    past = str(2**63)  # no database column holds it: it used to answer 500
    for name in ("invoice_id", "invoice.customer_id", "invoice_id[gte]"):
        r = client.get("/invoice_payments", params={name: past})
        assert r.status_code == 422 and r.json()["error"]["code"] == "RE-E101", name
    assert client.get("/invoice_payments", params={"invoice_id": 2**63 - 1}).status_code == 200


def test_a_duplicate_is_a_conflict(client):
    customer = {"name": "0", "tax_id": "000"}
    assert client.post("/customers", json=customer).status_code == 201
    r = client.post("/customers", json=customer)  # the unique tax id: it used to answer 500
    assert r.status_code == 409 and r.json()["error"]["code"] == "RE-E112"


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


def test_validated_schemas_take_the_texts_that_validate(client, document):
    amount = document["components"]["schemas"]["InvoiceCreate"]["properties"]["amount"]
    text = next(b for b in amount["anyOf"] if b["type"] == "string")
    assert re.fullmatch(text["pattern"], "12.50") and not re.search(text["pattern"], "")
    answer = client.post("/invoices", json={"customer": "Acme", "amount": ""})
    assert answer.status_code == 422  # what the document now rules out


def _decimal_schema(constraints):
    from decimal import Decimal
    from typing import Annotated

    import fastapi._compat.v2 as v2
    from pydantic import BaseModel, Field
    from resource_engine_fastapi.schemas import validated_schemas

    field = Annotated[Decimal, Field(**constraints)]

    class Body(BaseModel):
        value: field  # type: ignore[valid-type]

    generator = v2.GenerateJsonSchema
    with validated_schemas():
        schema = v2.GenerateJsonSchema().generate(Body.__pydantic_core_schema__)
    assert v2.GenerateJsonSchema is generator  # FastAPI's own again afterwards
    return field, schema["properties"]["value"]


@pytest.mark.parametrize(
    "constraints", [{}, {"max_digits": 6, "decimal_places": 2}, {"decimal_places": 3}, {"ge": 0}]
)
def test_the_decimal_pattern_matches_only_valid_decimals(constraints):
    from hypothesis import given, settings
    from hypothesis import strategies as st
    from pydantic import TypeAdapter

    field, schema = _decimal_schema(constraints)
    pattern = next(b for b in schema["anyOf"] if b["type"] == "string")["pattern"]
    validator = TypeAdapter(field)

    @settings(max_examples=300, derandomize=True, database=None)
    @given(st.from_regex(pattern, fullmatch=True))
    def validates(text: str) -> None:
        validator.validate_python(text)

    validates()
    assert not re.fullmatch(pattern, "1E5")  # exponents may overflow: left out
    if "ge" in constraints:
        assert not re.fullmatch(pattern, "-1")


@pytest.mark.parametrize(
    ("constraints", "bounds"),
    [
        ({"le": 100}, {"maximum": 100.0}),
        ({"gt": 0, "le": 100}, {"exclusiveMinimum": 0.0, "maximum": 100.0}),
        ({"ge": 5}, {"minimum": 5.0}),
        ({"multiple_of": "0.5"}, {"multipleOf": 0.5}),
    ],
)
def test_bounds_no_pattern_can_say_leave_the_number_alone(constraints, bounds):
    _, schema = _decimal_schema(constraints)
    assert schema == {"type": "number", **bounds, "title": "Value"}


def test_integers_take_64_bits_unless_bounded(client, document):
    from resource_engine_fastapi.schemas import INT64_MAX, INT64_MIN

    schemas = document["components"]["schemas"]
    tag = schemas["InvoiceTagCreate"]["properties"]["invoice_id"]
    assert (tag["minimum"], tag["maximum"]) == (INT64_MIN, INT64_MAX)
    listing = document["paths"]["/invoices"]["get"]["parameters"]
    offset = next(p for p in listing if p["name"] == "offset")["schema"]
    assert (offset["minimum"], offset["maximum"]) == (0, INT64_MAX)  # its own bound kept
    answer = client.get("/invoices", params={"offset": INT64_MAX + 1})
    assert answer.status_code == 422  # it was a 500
    read = schemas["InvoiceRead"]["properties"]["id"]
    assert "maximum" not in read  # answers aren't inputs
