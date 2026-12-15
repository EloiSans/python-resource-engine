"""Consumer contracts (Pact) of a REST repository, verified by a Resource Engine
service as provider: both sides of ``resource_engine_http.testing.PactContract``
and ``resource_engine_fastapi.testing.verify_pacts``."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("pact")

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry
from resource_engine.testing import InMemoryStore
from resource_engine.testing.contracts import CONTRACT_RESOURCE, ContractItem
from resource_engine_fastapi import install_exception_handlers, mount_resources
from resource_engine_fastapi.testing import PactVerification, verify_pacts
from resource_engine_http import RestEndpoint
from resource_engine_http.testing import PactContract


class ItemIn(BaseModel):
    name: str
    rank: int
    group: str = "a"


class ItemPatch(BaseModel):
    name: str | None = None
    rank: int | None = None
    group: str | None = None


class ItemOut(ItemIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ItemResource(Resource):
    """Items served by the upstream service (as in test_rest)."""

    name = CONTRACT_RESOURCE
    model = ContractItem
    schemas = {"create": ItemIn, "update": ItemPatch, "read": ItemOut}
    operations = ["list", "get", "create", "update", "delete"]


def make_registry(cls: type[Resource] = ItemResource) -> ResourceRegistry:
    registry = ResourceRegistry()
    registry.register(cls)
    return registry


def upstream_app(cls: type[Resource] = ItemResource) -> FastAPI:
    registry = make_registry(cls)
    store = InMemoryStore.from_registry(registry)
    app = FastAPI()
    install_exception_handlers(app)
    mount_resources(app, registry, ResourceManager(registry, store.unit_of_work))
    return app


ENDPOINT = RestEndpoint.for_dataclass(ContractItem, f"/{CONTRACT_RESOURCE}")

NAMES = [
    f"{CONTRACT_RESOURCE}:get",
    f"{CONTRACT_RESOURCE}:get:missing",
    f"{CONTRACT_RESOURCE}:list",
    f"{CONTRACT_RESOURCE}:create",
    f"{CONTRACT_RESOURCE}:update",
    f"{CONTRACT_RESOURCE}:delete",
]


@pytest.fixture
def contract():
    return PactContract(
        make_registry(), {CONTRACT_RESOURCE: ENDPOINT}, consumer="shop", provider="catalogue"
    )


def test_the_interactions_come_from_the_declarations(contract):
    assert contract.interactions() == NAMES
    for name in NAMES:
        assert contract.check(name) == "ok", name


def test_the_pact_file_states_shapes_and_is_stable(contract, tmp_path):
    path = contract.write(tmp_path)
    assert path == tmp_path / "shop-catalogue.json"
    data = json.loads(path.read_text())
    assert (data["consumer"]["name"], data["provider"]["name"]) == ("shop", "catalogue")
    by_description = {i["description"]: i for i in data["interactions"]}
    get = by_description[f"a request for {CONTRACT_RESOURCE} 1"]
    assert get["providerStates"] == [{"name": f"{CONTRACT_RESOURCE} 1 exists"}]
    assert get["request"] == {"method": "GET", "path": f"/{CONTRACT_RESOURCE}/1"}
    rules = get["response"]["matchingRules"]["body"]["$"]["matchers"]
    assert rules == [{"match": "type"}]  # the shape, not the values
    first = path.read_text()
    contract.write(tmp_path)
    assert path.read_text() == first


def test_a_resource_engine_service_honours_the_contract(contract, tmp_path):
    contract.write(tmp_path)
    results = verify_pacts(upstream_app, [tmp_path], provider="catalogue")
    assert len(results) == len(NAMES)
    assert set(results.values()) == {"ok"}, results


class ReadOnlyItems(ItemResource):
    """The same items, but the service doesn't let them be deleted."""

    operations = ["list", "get", "create", "update"]


def read_only_app() -> FastAPI:
    return upstream_app(ReadOnlyItems)


def test_a_service_that_breaks_the_contract_is_named(contract, tmp_path):
    contract.write(tmp_path)
    verification = PactVerification(read_only_app, [tmp_path], provider="catalogue")
    deletion = f"shop: the deletion of {CONTRACT_RESOURCE} 1"
    outcome = verification.check(deletion)
    assert "expected 204 but was 405" in outcome
    assert verification.check(f"shop: a request for {CONTRACT_RESOURCE} 1") == "ok"


async def no_record(manager):
    raise LookupError("nothing here")


def test_a_state_that_cannot_be_set_up_is_named_at_once(contract, tmp_path):
    contract.write(tmp_path)
    verification = PactVerification(
        upstream_app,
        [tmp_path],
        provider="catalogue",
        states={f"{CONTRACT_RESOURCE} 1 exists": no_record},
    )
    outcome = verification.check(f"shop: a request for {CONTRACT_RESOURCE} 1")
    assert outcome == f"provider state '{CONTRACT_RESOURCE} 1 exists': LookupError: nothing here"


def test_a_state_without_a_handler_is_named(tmp_path):
    (tmp_path / "x-catalogue.json").write_text(
        json.dumps(
            {
                "consumer": {"name": "x"},
                "provider": {"name": "catalogue"},
                "interactions": [
                    {
                        "type": "Synchronous/HTTP",
                        "description": "a ping",
                        "providerStates": [{"name": "the moon is full"}],
                        "request": {"method": "GET", "path": f"/{CONTRACT_RESOURCE}"},
                        "response": {"status": 200},
                    }
                ],
                "metadata": {"pactSpecification": {"version": "4.0"}},
            }
        )
    )
    verification = PactVerification(upstream_app, [tmp_path], provider="catalogue")
    assert verification.interactions() == ["x: a ping"]
    outcome = verification.check("x: a ping")
    assert outcome == "no handler for the provider state 'the moon is full': pass states="

    async def full_moon(manager):
        return None

    with_handler = PactVerification(
        upstream_app, [tmp_path], provider="catalogue", states={"the moon is full": full_moon}
    )
    assert with_handler.check("x: a ping") == "ok"
