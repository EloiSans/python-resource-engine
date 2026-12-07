"""The GraphQL contract check (docs/contracts.md): breaking and dangerous
changes between two schemas, the sunset of deprecated fields, the command
and the development MCP tool."""

from __future__ import annotations

import json
from pathlib import Path

from resource_engine_devtools.cli import main
from resource_engine_devtools.contracts import (
    graphql_breaking_changes,
    graphql_dangerous_changes,
)

OLD = """
type Query { invoices(status: String): [Invoice!]! legacy: Int }
type Invoice {
  id: ID!
  amount: String
  notes: String @deprecated(reason: "Deprecated; removed on 2020-01-01.")
  memo: String @deprecated(reason: "Deprecated; removed on 2999-01-01.")
}
enum Status { DRAFT }
type Old { a: Int @deprecated(reason: "Deprecated; removed on 2020-01-01.") }
"""

NEW = """
type Query { invoices(status: String!, page: Int!): [Invoice!]! }
type Invoice { id: ID! amount: Float }
enum Status { DRAFT PAID }
"""

REPO = Path(__file__).resolve().parents[3]


def test_breaking_changes():
    found = {(p.event_type, p.message) for p in graphql_breaking_changes(OLD, NEW)}
    assert ("Query.legacy", "Field Query.legacy was removed") in found
    assert ("Invoice.amount", "Field Invoice.amount changed type from String to Float") in found
    assert ("Invoice.memo", "Field Invoice.memo was removed") in found  # before its sunset
    assert any(p == "Query.invoices" and "required argument" in m for p, m in found)
    assert any(p == "Query.invoices" and "String to String!" in m for p, m in found)
    # deprecated, and the sunset has passed: they may go
    assert not any(p in ("Invoice.notes", "Old") for p, _ in found)
    assert graphql_breaking_changes(OLD, OLD) == []


def test_dangerous_changes():
    assert [p.message for p in graphql_dangerous_changes(OLD, NEW)] == [
        "Enum value Status.PAID was added"
    ]


def test_files_and_text(tmp_path):
    old = tmp_path / "schema.graphql"
    old.write_text(OLD, encoding="utf-8")
    assert graphql_breaking_changes(old, NEW) == graphql_breaking_changes(str(old), NEW)
    assert graphql_breaking_changes(old, NEW)


def test_the_command(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(REPO)  # the example's [tool.resource-engine] graphql
    assert main(["docs", "graphql"]) == 0
    sdl = capsys.readouterr().out
    assert "type Invoice" in sdl
    published = tmp_path / "schema.graphql"
    published.write_text(sdl, encoding="utf-8")
    assert main(["docs", "graphql", "--check", str(published)]) == 0
    assert "Same as the published schema." in capsys.readouterr().out
    published.write_text(sdl + "\ntype Gone { a: Int }\n", encoding="utf-8")
    assert main(["docs", "graphql", "--json", "--check", str(published)]) == 1
    data = json.loads(capsys.readouterr().out)
    assert (
        data["breaking"] == [{"event_type": "Gone", "path": "", "message": "Gone was removed"}]
        and data["changed"] is True
    )
