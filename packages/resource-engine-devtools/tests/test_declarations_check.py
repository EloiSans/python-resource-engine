"""RE-C008: behaviour or bulk inside a resource declaration."""

from __future__ import annotations

from dataclasses import dataclass

from invoices.bootstrap import tenant_registry
from pydantic import BaseModel, ConfigDict
from resource_engine import Listing, Resource, ResourceRegistry
from resource_engine_devtools import declarations_check
from resource_engine_devtools.declarations_check import check_declarations


@dataclass
class Item:
    name: str
    id: int | None = None


class ItemIn(BaseModel):
    name: str


class ItemOut(ItemIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ItemResource(Resource):
    """Items."""

    model = Item
    schemas = {"create": ItemIn, "read": ItemOut}
    operations = ["list", "create"]
    listing = Listing(sortable=sorted(["name", "id"], key=lambda f: f))

    @classmethod
    def build_entity(cls, data, ctx):  # type: ignore[no-untyped-def]  # mapping: allowed
        return Item(name=data.name)

    @classmethod
    def total(cls, items):  # type: ignore[no-untyped-def]  # behaviour: reported
        return len(items)


def _registry(*resources: type[Resource]) -> ResourceRegistry:
    registry = ResourceRegistry()
    for resource in resources:
        registry.register(resource)
    return registry


def test_behaviour_in_a_declaration_is_reported():
    found = check_declarations(_registry(ItemResource))
    assert [(v.code, v.message) for v in found] == [
        ("RE-C008", "ItemResource has a lambda in its declaration"),
        ("RE-C008", "ItemResource defines the method total() in its declaration"),
    ]
    assert all(v.path.endswith("test_declarations_check.py") and v.line > 0 for v in found)
    base = f"{__name__}.ItemResource"
    assert [v.target for v in found] == [f"{base}.listing", f"{base}.total"]


def test_long_declarations_are_reported(monkeypatch):
    class Short(Resource):
        """Short."""

        name = "short"
        model = Item
        schemas = {"read": ItemOut}
        operations = ["get"]

    assert check_declarations(_registry(Short)) == []
    monkeypatch.setattr(declarations_check, "MAX_LINES", 3)
    [too_long] = check_declarations(_registry(Short))
    assert too_long.message == "Short's declaration is 4 lines long (more than 3)"
    assert too_long.target.endswith("Short:length")


def test_the_reference_module_is_clean():
    assert check_declarations(tenant_registry) == []
