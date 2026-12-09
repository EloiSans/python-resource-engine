"""``[tool.resource-engine.check.ignore]``: findings accepted with a reason."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Listing, Resource, ResourceRegistry
from resource_engine_devtools.check import Violation, check_domain_imports
from resource_engine_devtools.cli import main
from resource_engine_devtools.ignores import (
    Ignore,
    IgnoreConfigError,
    apply_ignores,
    load_ignores,
)
from sqlalchemy import Column, Index, Integer, MetaData, String, Table


@dataclass
class Order:
    status: str
    total: int = 0
    id: int | None = None


class OrderIn(BaseModel):
    status: str
    total: int = 0


class OrderOut(OrderIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class OrderResource(Resource):
    name = "orders"
    model = Order
    schemas = {"create": OrderIn, "read": OrderOut}
    operations = ["list", "get", "create"]
    listing = Listing(filterable=["status"], sortable=["id", "total"])


def orders_registry() -> ResourceRegistry:
    out = ResourceRegistry()
    out.register(OrderResource)
    return out


def orders_tables() -> MetaData:
    """``orders`` with an index on ``status`` only: ``total`` is reported."""
    metadata = MetaData()
    Table(
        "orders",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("status", String(20)),
        Column("total", Integer),
        Index("ix_status", "status"),
    )
    return metadata


def finding(code: str = "RE-C012", target: str | None = "orders.total") -> Violation:
    return Violation(code, "app.py", 1, "message", "hint", target)


@pytest.mark.parametrize(
    ("key", "target", "matched"),
    [
        ("orders.total", "orders.total", True),
        ("orders", "orders.total", True),  # a resource covers its fields
        ("shop.billing.domain", "shop.billing.domain.money:sqlalchemy", True),
        ("shop.billing.domain.money", "shop.billing.domain.money:sqlalchemy", True),
        ("order", "orders.total", False),  # only whole segments
        ("orders.total", "orders", False),
        ("orders.total.x", "orders.total", False),
    ],
)
def test_keys_match_whole_targets_or_their_start(key, target, matched):
    assert Ignore("RE-C012", key, "why").matches(finding(target=target)) is matched


def test_codes_must_agree_and_findings_without_a_target_stay():
    ignore = Ignore("RE-C012", "orders", "why")
    assert not ignore.matches(finding(code="RE-C011"))
    assert not ignore.matches(finding(target=None))


def test_ignores_load_from_the_configuration():
    config = {"check": {"ignore": {"RE-C012": {"orders.total": "  small table  "}}}}
    assert load_ignores(config) == [Ignore("RE-C012", "orders.total", "small table")]
    assert load_ignores({}) == []


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ({"C012": {"x": "why"}}, "not a check rule"),
        ({"RE-C005": {"x": "why"}}, "can't be ignored"),
        ({"RE-C010": {"x": "why"}}, "can't be ignored"),
        ({"RE-C012": ["orders.total"]}, "must map each target to its reason"),
        ({"RE-C012": {"orders.total": ""}}, "give the reason"),
        ({"RE-C012": {"orders.total": True}}, "give the reason"),
    ],
)
def test_malformed_ignores_are_refused(table, message):
    with pytest.raises(IgnoreConfigError, match=message):
        load_ignores({"check": {"ignore": table}})


def test_apply_splits_kept_ignored_and_unused():
    total, status = finding(target="orders.total"), finding(target="orders.status")
    used = Ignore("RE-C012", "orders.total", "small table")
    stale = Ignore("RE-C012", "customers.name", "gone")
    outcome = apply_ignores([total, status], [used, stale])
    assert outcome.violations == [status]
    assert outcome.ignored == [(total, used)]
    assert outcome.unused == [stale]


def test_domain_imports_are_named_by_module(tmp_path):
    domain = tmp_path / "shop" / "billing" / "domain"
    domain.mkdir(parents=True)
    for package in (tmp_path / "shop", tmp_path / "shop" / "billing", domain):
        (package / "__init__.py").write_text("")
    (domain / "money.py").write_text("from sqlalchemy import Numeric\n")
    (violation,) = check_domain_imports(tmp_path)
    assert violation.target == "shop.billing.domain.money:sqlalchemy"


def _project(tmp_path, monkeypatch, ignore: str) -> None:
    module = type(sys)("ignoring_app")
    module.registry = orders_registry()
    module.metadata = orders_tables()
    monkeypatch.setitem(sys.modules, "ignoring_app", module)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.resource-engine]\nregistry = "ignoring_app:registry"\n'
        'metadata = "ignoring_app:metadata"\n' + ignore
    )
    monkeypatch.chdir(tmp_path)


def test_check_accepts_ignored_findings_and_lists_them(tmp_path, monkeypatch, capsys):
    _project(
        tmp_path,
        monkeypatch,
        "[tool.resource-engine.check.ignore.RE-C012]\n"
        '"orders.total" = "A few hundred rows: a scan costs less than the index."\n'
        '"customers.name" = "Removed since."\n',
    )
    assert main(["check", "--json", "."]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["passed"] and data["violations"] == []
    (ignored,) = data["ignored"]
    assert ignored["target"] == "orders.total" and ignored["reason"].startswith("A few")
    assert data["unused_ignores"] == [
        {"code": "RE-C012", "target": "customers.name", "reason": "Removed since."}
    ]
    assert main(["check", "."]) == 0
    text = capsys.readouterr().out
    assert "No violations." in text
    assert "RE-C012 orders.total: A few hundred rows" in text
    assert "matched nothing" in text and "'customers.name'" in text


def test_check_without_the_ignore_still_fails(tmp_path, monkeypatch, capsys):
    _project(tmp_path, monkeypatch, "")
    assert main(["check", "--json", "."]) == 1
    data = json.loads(capsys.readouterr().out)
    assert [v["target"] for v in data["violations"]] == ["orders.total"]


def test_check_refuses_a_malformed_ignore(tmp_path, monkeypatch, capsys):
    _project(tmp_path, monkeypatch, '[tool.resource-engine.check.ignore.RE-C012]\n"x" = ""\n')
    assert main(["check", "."]) == 2
    assert "give the reason" in capsys.readouterr().out
