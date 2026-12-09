"""Seed policies with ``related`` conditions: ``check`` RE-C010 and RE-C011,
the "access" edges of the graph and the sentences of the generated docs."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Access, Resource, ResourceRegistry
from resource_engine.authz import AuthzConfig, SystemRole
from resource_engine_devtools.cli import main
from resource_engine_devtools.documentation import introspect
from resource_engine_devtools.documentation.generators.markdown import render_markdown
from resource_engine_devtools.documentation.generators.mermaid import render_dependencies
from resource_engine_devtools.documentation.i18n import docs_locale
from resource_engine_devtools.related_check import (
    access_docs,
    check_related,
    indexed,
    load_metadata,
)
from sqlalchemy import Column, Index, Integer, MetaData, String, Table
from sqlalchemy.orm import registry as orm_registry


@dataclass
class Board:
    name: str
    id: int | None = None


@dataclass
class Seat:
    board_id: int | None
    user_id: str | None
    role: str = "member"
    id: int | None = None


class BoardIn(BaseModel):
    name: str


class BoardOut(BoardIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class SeatIn(BaseModel):
    board_id: int | None = None
    user_id: str | None = None
    role: str = "member"


class SeatOut(SeatIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class BoardResource(Resource):
    name = "boards"
    model = Board
    schemas = {"create": BoardIn, "update": BoardIn, "read": BoardOut}
    operations = ["list", "get", "create", "update"]


class SeatResource(Resource):
    name = "seats"
    model = Seat
    schemas = {"create": SeatIn, "read": SeatOut}
    operations = ["list", "get", "create"]


metadata = MetaData()
seats = Table(
    "seats",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("board_id", Integer),
    Column("user_id", String(50)),
    Column("role", String(10)),
)
indexed_metadata = MetaData()
Table(
    "seats",
    indexed_metadata,
    Column("id", Integer, primary_key=True),
    Column("board_id", Integer),
    Column("user_id", String(50)),
    Column("role", String(10)),
    Index("ix_seats_board_user", "board_id", "user_id"),
)


def app() -> ResourceRegistry:
    registry = ResourceRegistry()
    registry.register(BoardResource)
    registry.register(SeatResource)
    return registry


def seated(where=None, on=None, resource="seats"):
    mine = {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]}
    return {
        "related": {
            "resource": resource,
            "on": on or {"board_id": "resource.id"},
            "where": mine if where is None else {"and": [mine, where]},
        }
    }


SEED = [
    {
        "name": "Members see their boards",
        "effect": "allow",
        "subjects": {"roles": ["staff"]},
        "actions": ["boards:list", "boards:get"],
        "condition": seated(),
    },
    {"name": "Seats", "effect": "allow", "subjects": {"everyone": True}, "actions": ["seats:*"]},
]


def test_a_valid_seed_with_an_index_passes():
    assert check_related(app(), SEED, indexed_metadata) == []
    assert indexed(app(), indexed_metadata, "seats", ["user_id", "board_id"]) is True
    assert indexed(app(), None, "seats", ["board_id"]) is None


def test_columns_without_an_index_are_reported():
    (violation,) = check_related(app(), SEED, metadata, source="app:SEED")
    assert violation.code == "RE-C011" and violation.path == "app:SEED"
    assert violation.target == "seats:Members see their boards"
    assert "seats(board_id)" in violation.message and "index" in violation.hint
    assert indexed(app(), metadata, "seats", ["board_id"]) is False
    # the primary key counts as an index
    assert indexed(app(), metadata, "seats", ["id"]) is True


@pytest.mark.parametrize(
    ("condition", "message"),
    [
        (seated(resource="nowhere"), "unknown resource 'nowhere'"),
        (seated(on={"desk_id": "resource.id"}), "seats has no field 'desk_id'"),
        (seated(on={"board_id": "resource.nope"}), "unknown attribute 'resource.nope'"),
        (seated(where={"eq": [{"attr": "related.colour"}, "red"]}), "unknown attribute"),
        (
            seated(
                where=seated(
                    where=seated(
                        where=seated(on={"board_id": "related.board_id"}),
                        on={"board_id": "related.board_id"},
                    ),
                    on={"board_id": "related.board_id"},
                )
            ),
            "nests at most 3 levels deep",
        ),
    ],
)
def test_conditions_the_engine_would_refuse(condition, message):
    seed = [{**SEED[0], "condition": condition}]
    (violation,) = check_related(app(), seed)
    assert violation.code == "RE-C010" and message in violation.message


def test_the_graph_draws_an_access_edge():
    graph = introspect(app(), policies=SEED).dependencies
    access = [(e.source, e.target, e.kind, e.label) for e in graph.edges if e.kind == "access"]
    assert access == [("resource:boards", "resource:seats", "access", "Members see their boards")]
    assert "access: Members see their boards" in render_dependencies(graph)
    assert introspect(app()).dependencies.edges == []


def test_the_docs_say_who_can_see_the_records():
    authz = AuthzConfig(system_roles=[SystemRole.admin()])
    model = introspect(app(), authz, policies=SEED, metadata=metadata)
    (doc,) = model.access
    assert doc.resources == ["boards"] and doc.unindexed == ["seats(board_id)"]
    pages = {}
    for locale in ("en", "ca", "es"):
        with docs_locale(None if locale == "en" else locale):
            pages[locale] = render_markdown(model)["permissions.md"]
    assert (
        "- **Members see their boards**: users with the role `staff` with a `seats` record on "
        "the record (`board_id` = `id`) may `boards:get`, `boards:list`."
    ) in pages["en"]
    assert "Warning: `seats(board_id)` has no index" in pages["en"]
    assert "els usuaris amb el rol `staff` amb un registre de `seats`" in pages["ca"]
    assert "Accés a través de registres relacionats" in pages["ca"]
    assert "los usuarios con el rol `staff` con un registro de `seats`" in pages["es"]
    assert "no tiene índice" in pages["es"]
    deny = {
        **SEED[0],
        "effect": "deny",
        "subjects": {"everyone": True},
        "condition": {"or": [seated(), seated(where=seated(on={"board_id": "related.board_id"}))]},
    }
    (other,) = access_docs(app(), [deny])
    model.access = [other]
    page = render_markdown(model)["permissions.md"]
    assert "everyone signed in with a `seats` record" in page
    assert "and through `seats`" in page and "may not" in page


def test_check_reads_the_seed_and_the_tables_from_pyproject(tmp_path, monkeypatch, capsys):
    module = type(sys)("boards_app")
    module.registry = app()
    module.SEED = SEED
    module.metadata = metadata
    monkeypatch.setitem(sys.modules, "boards_app", module)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.resource-engine]\nregistry = "boards_app:registry"\n'
        'policies = "boards_app:SEED"\nmetadata = "boards_app:metadata"\n'
    )
    monkeypatch.chdir(tmp_path)
    assert main(["check", "--json", "."]) == 1
    codes = [v["code"] for v in json.loads(capsys.readouterr().out)["violations"]]
    assert "RE-C011" in codes
    module.metadata = indexed_metadata
    main(["check", "--json", "."])
    codes = [v["code"] for v in json.loads(capsys.readouterr().out)["violations"]]
    assert "RE-C011" not in codes
    assert main(["graph", "--json"]) == 0
    assert "access" in capsys.readouterr().out


def test_load_metadata():
    assert load_metadata(None) is None
    assert load_metadata("not_a_module_anywhere:metadata") is None
    assert load_metadata(f"{__name__}:metadata") is metadata


def test_mapped_models_give_their_table():
    @dataclass
    class Desk:
        id: int | None = None

    class DeskResource(Resource):
        name = "desks"
        model = Desk
        schemas = {"read": BaseModel}
        operations = ["get"]

    table = Table("desk_table", MetaData(), Column("id", Integer, primary_key=True))
    orm_registry().map_imperatively(Desk, table)
    registry = ResourceRegistry()
    registry.register(DeskResource)
    assert indexed(registry, MetaData(), "desks", ["id"]) is True
    assert indexed(registry, MetaData(), "unknown", ["id"]) is None


def test_an_index_may_lead_with_the_columns_the_where_fixes():
    # the index docs/permissions.md recommends: the where columns first
    where_first = MetaData()
    Table(
        "seats",
        where_first,
        Column("id", Integer, primary_key=True),
        Column("board_id", Integer),
        Column("user_id", String(50)),
        Column("role", String(10)),
        Index("ix_seats_user_board", "user_id", "board_id"),
    )
    assert check_related(app(), SEED, where_first) == []
    assert indexed(app(), where_first, "seats", ["board_id"]) is False
    assert indexed(app(), where_first, "seats", ["board_id"], ["user_id"]) is True
    (doc,) = access_docs(app(), SEED, where_first)
    assert doc.unindexed == []
    # a column the where doesn't fix can't lead
    role_first = MetaData()
    Table(
        "seats",
        role_first,
        Column("id", Integer, primary_key=True),
        Column("board_id", Integer),
        Column("user_id", String(50)),
        Column("role", String(10)),
        Index("ix_seats_role_board", "role", "board_id"),
    )
    (violation,) = check_related(app(), SEED, role_first)
    assert violation.code == "RE-C011"
    assert "seats(user_id, board_id)" in violation.hint
    owners = [{**SEED[0], "condition": seated(where={"eq": [{"attr": "related.role"}, "owner"]})}]
    assert check_related(app(), owners, role_first) == []


def test_only_equalities_under_and_fix_columns():
    from resource_engine_devtools.related_check import fixed_columns

    mine = {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]}
    assert fixed_columns(mine) == ["user_id"]
    assert fixed_columns({"eq": [{"attr": "subject.id"}, {"attr": "related.user_id"}]}) == [
        "user_id"
    ]
    assert fixed_columns({"and": [mine, {"eq": [{"attr": "related.role"}, "owner"]}]}) == [
        "user_id",
        "role",
    ]
    assert fixed_columns({"or": [mine]}) == []
    assert fixed_columns({"not": mine}) == []
    assert fixed_columns({"eq": [{"attr": "related.a"}, {"attr": "related.b"}]}) == []
    assert fixed_columns({"gt": [{"attr": "related.n"}, 1]}) == []
    assert fixed_columns(None) == []


def test_the_tenant_of_the_related_resource_may_lead():
    class TenantSeatResource(SeatResource):
        name = "tenant_seats"
        access = Access(tenant_field="role")  # any column stands in for the tenant here

    registry = app()
    registry.register(TenantSeatResource)
    tenant_first = MetaData()
    Table(
        "tenant_seats",
        tenant_first,
        Column("id", Integer, primary_key=True),
        Column("board_id", Integer),
        Column("user_id", String(50)),
        Column("role", String(10)),
        Index("ix_tenant_seats", "role", "board_id"),
    )
    seed = [{**SEED[0], "condition": seated(resource="tenant_seats")}]
    assert check_related(registry, seed, tenant_first) == []
