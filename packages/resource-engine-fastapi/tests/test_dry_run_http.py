"""``?dry_run=true`` on every write route: the real answer, marked, and nothing saved
(the invoices example on SQLite)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from invoices.app import create_app
from invoices.devtokens import Tokens
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool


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


DRY = {"dry_run": "true"}


def test_create_answers_201_and_saves_nothing(client):
    r = client.post("/invoices", params=DRY, json={"customer": "ACME", "amount": "10"})
    assert r.status_code == 201 and r.headers["Dry-Run"] == "true"
    assert r.headers["Dry-Run-Events"] == "ResourceCreated"
    assert r.json()["status"] == "draft"
    assert client.get("/invoices").json()["total"] == 0
    real = client.post("/invoices", json={"customer": "ACME", "amount": "10"})
    assert real.status_code == 201 and "Dry-Run" not in real.headers


def test_update_transition_and_delete(client):
    invoice = client.post("/invoices", json={"customer": "ACME", "amount": "10"}).json()
    path = f"/invoices/{invoice['id']}"
    r = client.patch(path, params=DRY, json={"amount": "20"})
    assert r.status_code == 200 and r.json()["amount"] == "20"  # as the real update answers
    assert r.headers["Dry-Run"] == "true"
    r = client.post(f"{path}/transitions/submit", params=DRY)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    r = client.delete(path, params=DRY)
    assert r.status_code == 204 and r.headers["Dry-Run"] == "true"
    assert r.headers["Dry-Run-Events"] == "ResourceDeleted"
    stored = client.get(path).json()
    assert (stored["amount"], stored["status"]) == ("10.00", "draft")


def test_errors_are_the_real_ones(client):
    invoice = client.post("/invoices", json={"customer": "ACME", "amount": "10"}).json()
    r = client.post(f"/invoices/{invoice['id']}/transitions/pay", params=DRY)
    assert r.status_code == 409 and r.json()["error"]["code"] == "RE-E201"
    r = client.patch(f"/invoices/{invoice['id']}", params=DRY, json={"amount": "x"})
    assert r.status_code == 422


def test_a_dry_run_approve_runs_the_follow_up_and_names_the_email(client):
    customer = client.post(
        "/customers", json={"name": "ACME", "tax_id": "B11111111", "email": "ap@acme.test"}
    ).json()
    invoice = client.post(
        "/invoices", json={"customer": "ACME", "amount": "10", "customer_id": customer["id"]}
    ).json()
    path = f"/invoices/{invoice['id']}"
    client.post(f"{path}/transitions/submit")
    r = client.post(
        f"{path}/documents/signed_pdf",
        files={"file": ("signada.pdf", b"%PDF-1.7", "application/pdf")},
    )
    assert r.status_code == 201
    r = client.post(f"{path}/transitions/approve", params=DRY)
    assert (r.json()["status"], r.json()["delivery_status"]) == ("approved", "sent")
    # approve, its hook's email request, then the follow-up send; none was published
    assert r.headers["Dry-Run-Events"] == ("TransitionExecuted, EmailRequested, TransitionExecuted")
    stored = client.get(path).json()
    assert (stored["status"], stored["delivery_status"]) == ("pending", "unsent")


def test_the_openapi_document_offers_it(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path, method in [
        ("/invoices", "post"),
        ("/invoices/{entity_id}", "patch"),
        ("/invoices/{entity_id}", "delete"),
        ("/invoices/{entity_id}/transitions/approve", "post"),
    ]:
        names = [p["name"] for p in paths[path][method]["parameters"]]
        assert "dry_run" in names, (path, method)
