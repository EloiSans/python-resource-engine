"""``check`` RE-C012: the fields lists filter or sort by need an index."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict
from resource_engine import Access, Listing, Resource, ResourceRegistry
from resource_engine_devtools.cli import main
from resource_engine_devtools.listing_check import check_listing
from sqlalchemy import Column, Index, Integer, MetaData, String, Table


@dataclass
class Order:
    status: str
    org: str | None = None
    total: int = 0
    id: int | None = None


class OrderIn(BaseModel):
    status: str
    total: int = 0


class OrderOut(OrderIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    org: str | None = None


class OrderResource(Resource):
    name = "orders"
    model = Order
    schemas = {"create": OrderIn, "read": OrderOut}
    operations = ["list", "get", "create"]
    listing = Listing(filterable=["status"], sortable=["id", "total"])


class TenantOrderResource(OrderResource):
    name = "tenant_orders"
    access = Access(tenant_field="org")


def tables(name: str, *indexes: Index) -> MetaData:
    metadata = MetaData()
    Table(
        name,
        metadata,
        Column("id", Integer, primary_key=True),
        Column("status", String(20)),
        Column("org", String(20)),
        Column("total", Integer),
        *indexes,
    )
    return metadata


def registry(*resources: type[Resource]) -> ResourceRegistry:
    out = ResourceRegistry()
    for resource in resources:
        out.register(resource)
    return out


def test_unindexed_list_fields_are_reported():
    status, total = check_listing(registry(OrderResource), tables("orders"))
    assert status.code == total.code == "RE-C012"
    assert status.path.endswith("test_listing_check.py") and status.line > 0
    # one finding per field, named for ignores; the primary key serves id
    assert (status.target, total.target) == ("orders.status", "orders.total")
    assert "orders: lists filter or sort by status with no index" in status.message
    assert "orders(status)" in status.hint


def test_indexed_fields_pass():
    metadata = tables("orders", Index("ix_status", "status"), Index("ix_total", "total", "id"))
    assert check_listing(registry(OrderResource), metadata) == []


def test_a_composite_index_serves_only_its_leading_column():
    metadata = tables("orders", Index("ix_status_total", "status", "total"))
    (violation,) = check_listing(registry(OrderResource), metadata)
    assert violation.target == "orders.total"


def test_the_tenant_counts_as_filtered_and_may_lead():
    reg = registry(TenantOrderResource)
    found = check_listing(reg, tables("tenant_orders"))
    assert [v.target for v in found] == [
        "tenant_orders.org",
        "tenant_orders.status",
        "tenant_orders.total",
    ]
    assert "tenant_orders(org)" in found[0].hint
    assert "tenant_orders(org, status)" in found[1].hint
    metadata = tables(
        "tenant_orders",
        Index("ix_org_status", "org", "status"),
        Index("ix_org_total", "org", "total"),
    )
    assert check_listing(reg, metadata) == []


def test_without_tables_nothing_is_checked():
    assert check_listing(registry(OrderResource), None) == []
    assert check_listing(registry(OrderResource), MetaData()) == []


def test_check_reads_the_tables_from_pyproject(tmp_path, monkeypatch, capsys):
    module = type(sys)("orders_app")
    module.registry = registry(OrderResource)
    module.metadata = tables("orders")
    monkeypatch.setitem(sys.modules, "orders_app", module)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.resource-engine]\nregistry = "orders_app:registry"\n'
        'metadata = "orders_app:metadata"\n'
    )
    monkeypatch.chdir(tmp_path)
    assert main(["check", "--json", "."]) == 1
    codes = [v["code"] for v in json.loads(capsys.readouterr().out)["violations"]]
    assert "RE-C012" in codes
    module.metadata = tables("orders", Index("ix_status", "status"), Index("ix_total", "total"))
    main(["check", "--json", "."])
    codes = [v["code"] for v in json.loads(capsys.readouterr().out)["violations"]]
    assert "RE-C012" not in codes
