"""Query-engine resources: conditions compiled to SQL with parameters."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from resource_engine import ListQuery
from resource_engine.errors import ConditionNotSupported, OperationNotEnabled
from resource_engine.querying import BIGQUERY, TRINO, Compiler, QueryEngineRepository


def test_conditions_become_parameterised_sql():
    compiler = Compiler(TRINO)
    where = compiler.condition(
        {
            "and": [
                {"eq": [{"attr": "resource.region"}, "EU"]},
                {"or": [
                    {"ge": [{"attr": "resource.amount"}, 100]},
                    {"in": [{"attr": "resource.status"}, ["open", "late"]]},
                ]},
                {"not": {"eq": [{"attr": "resource.owner"}, None]}},
                {"contains": [{"attr": "resource.tags"}, "vip"]},
            ]
        }
    )  # fmt: skip
    assert where == (
        '("region" = ? AND ("amount" >= ? OR "status" IN (?, ?))'
        ' AND (NOT COALESCE("owner" IS NULL, FALSE)) AND contains("tags", ?))'
    )
    assert compiler.params == ["EU", 100, "open", "late", "vip"]
    bq = Compiler(BIGQUERY)
    assert bq.condition({"contains": [{"attr": "resource.tags"}, "x"]}) == "? IN UNNEST(`tags`)"
    assert (
        BIGQUERY.page(20, 10) == " LIMIT 10 OFFSET 20"
        and TRINO.page(20, 10) == " OFFSET 20 LIMIT 10"
    )
    with pytest.raises(ConditionNotSupported):
        Compiler(TRINO).condition({"eq": [{"attr": "subject.id"}, "x"]})
    with pytest.raises(ConditionNotSupported):
        TRINO.identifier('a"; DROP TABLE x; --')


@dataclass
class Sale:
    region: str
    amount: int
    id: int | None = None


class FakeEngine:
    dialect = TRINO

    def __init__(self) -> None:
        self.calls = []

    async def query(self, sql, params):
        self.calls.append((sql, list(params)))
        if sql.startswith("SELECT COUNT"):
            return [{"total": 3}]
        return [{"region": "EU", "amount": 5, "id": 1}]


async def test_repository_lists_with_one_count_and_one_page():
    engine = FakeEngine()
    repo = QueryEngineRepository(engine, "lake.sales", Sale)
    page = await repo.list(
        ListQuery(offset=10, limit=5, filters={"region": "EU"}, order_by=["-amount"],
                  condition={"gt": [{"attr": "resource.amount"}, 1]})
    )  # fmt: skip
    assert page.total == 3 and page.items == [Sale("EU", 5, 1)]
    count, select = engine.calls
    assert count == (
        'SELECT COUNT(*) AS total FROM "lake"."sales" WHERE "region" = ? AND "amount" > ?',
        ["EU", 1],
    )
    assert select[0].endswith(
        'ORDER BY "amount" DESC NULLS FIRST, "id" ASC NULLS LAST OFFSET 10 LIMIT 5'
    )  # id breaks ties
    assert await repo.get(1) == Sale("EU", 5, 1)
    with pytest.raises(OperationNotEnabled):
        await repo.add(Sale("EU", 1))


# ---------------------------------------------------------------- injection

#: Values written to break out of a string literal or a statement.
HOSTILE = [
    "x' OR '1'='1",
    "'; DROP TABLE sales; --",
    "EU'--",
    "a''b",
    "\\'; SELECT 1; --",
    "' UNION SELECT secret FROM users --",
    '" OR "1"="1',
    "`; DROP TABLE sales; --",
    "line\nbreak'; --",
    "nul\x00byte",
]


def _string_literal(text: str) -> bool:
    """One SQL string literal: quoted, every quote inside doubled."""
    if len(text) < 2 or text[0] != "'" or text[-1] != "'":
        return False
    inside = text[1:-1]
    return "'" not in inside.replace("''", "")


@pytest.mark.parametrize("dialect", [TRINO, BIGQUERY], ids=lambda d: d.name)
@pytest.mark.parametrize("value", HOSTILE)
async def test_hostile_values_are_parameters_never_sql(dialect, value):
    engine = FakeEngine()
    engine.dialect = dialect
    repo = QueryEngineRepository(engine, "lake.sales", Sale)
    await repo.list(
        ListQuery(
            filters={"region": value},
            order_by=["-amount"],
            condition={"or": [
                {"eq": [{"attr": "resource.region"}, value]},
                {"in": [{"attr": "resource.region"}, [value, "EU"]]},
                {"contains": [{"attr": "resource.tags"}, value]},
                {"icontains": [{"attr": "resource.region"}, value]},
            ]},
        )
    )  # fmt: skip
    await repo.get(value)
    for sql, params in engine.calls:
        sql = sql.replace(" ESCAPE '\\'", "")  # the one literal: LIKE's escape character
        assert value not in sql and "'" not in sql, sql  # the SQL holds no literal at all
        assert value in params


@pytest.mark.parametrize("dialect", [TRINO, BIGQUERY], ids=lambda d: d.name)
def test_search_words_are_escaped_like_patterns(dialect):
    compiler = Compiler(dialect)
    where = compiler.condition({"icontains": [{"attr": "resource.region"}, "50%_O'B\\x"]})
    q = dialect.quote
    assert where.startswith(f"LOWER({q}region{q}) LIKE ?")
    assert compiler.params == ["%50\\%\\_o'b\\\\x%"]  # lower case, wildcards escaped


@pytest.mark.parametrize(
    "query",
    [
        ListQuery(filters={'region" = region OR 1=1 --': "x"}),
        ListQuery(order_by=["amount; DROP TABLE sales"]),
        ListQuery(order_by=['-"amount"']),
        ListQuery(condition={"eq": [{"attr": "resource.region) OR (1=1"}, "x"]}),
        ListQuery(condition={"eq": [{"attr": "resource.a b"}, "x"]}),
        ListQuery(condition={"eq": [{"attr": "subject.id"}, "x"]}),
        ListQuery(condition={"raw": "1=1"}),
        ListQuery(condition={"icontains": [{"attr": "resource.region"}, {"attr": "resource.x"}]}),
        ListQuery(filters={"amount": float("nan")}),
        ListQuery(filters={"amount": float("inf")}),
    ],
    ids=[
        "filter name",
        "order",
        "quoted order",
        "attr",
        "attr with space",
        "subject",
        "unknown operator",
        "icontains on a column",
        "nan",
        "infinity",
    ],
)
async def test_hostile_names_and_operators_are_refused_before_any_query(query):
    engine = FakeEngine()
    repo = QueryEngineRepository(engine, "lake.sales", Sale)
    with pytest.raises(ConditionNotSupported):
        await repo.list(query)
    assert engine.calls == []


@pytest.mark.parametrize("name", ['sales"; DROP TABLE x', "lake..sales", "lake.sales ", "s`x"])
def test_hostile_table_names_are_refused(name):
    for dialect in (TRINO, BIGQUERY):
        with pytest.raises(ConditionNotSupported):
            dialect.identifier(name)


def test_paging_numbers_are_numbers():
    assert TRINO.page(10, 5) == " OFFSET 10 LIMIT 5"
    with pytest.raises(ValueError):
        TRINO.page("1; DROP TABLE x", 5)  # type: ignore[arg-type]


def test_query_engines_refuse_related_conditions():
    """They don't join: ``related`` fails closed with RE-E705."""
    condition = {"related": {"resource": "other", "on": {"id": "resource.id"}}}
    with pytest.raises(ConditionNotSupported, match="related"):
        Compiler(TRINO).condition(condition)
    assert QueryEngineRepository.supports_related is False
