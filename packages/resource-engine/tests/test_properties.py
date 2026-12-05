"""Property-based tests (Hypothesis) of the code that reads what clients send:
filter keys and values, search text, and the condition language that
permissions and filters become."""

from __future__ import annotations

import re
from contextlib import closing
from dataclasses import dataclass

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from pydantic import BaseModel
from resource_engine.application.query import ListQuery
from resource_engine.application.searching import (
    FILTER_OPERATORS,
    MAX_WORD,
    MAX_WORDS,
    like_pattern,
    operator_filters,
    search_condition,
    search_words,
    split_operator,
)
from resource_engine.authz.conditions import (
    UNKNOWN,
    Env,
    conjunction,
    disjunction,
    evaluate,
    matches,
    negation,
    partial,
)
from resource_engine.errors import InvalidQuery
from resource_engine.querying import Compiler, Dialect

# ---------------------------------------------------------------- filter keys

names = st.text(st.characters(exclude_characters="[]", exclude_categories=("Cs",)), min_size=1)


@given(names, st.from_regex(r"[a-z]+", fullmatch=True))
def test_a_key_with_an_operator_splits_into_the_field_and_the_operator(name, op):
    assert split_operator(f"{name}[{op}]") == (name, op)


@given(names)
def test_a_key_without_an_operator_is_the_field(name):
    assert split_operator(name) == (name, None)


@given(st.text())
def test_any_key_splits_without_failing(key):
    name, op = split_operator(key)
    assert op is None or f"{name}[{op}]" == key


# ---------------------------------------------------------------- filter values


class Row(BaseModel):
    amount: int | None = None
    name: str | None = None
    paid: bool | None = None


@dataclass
class Entity:
    amount: int | None = None
    name: str | None = None
    paid: bool | None = None


COMPARE = {
    "lt": lambda a, b: a < b,
    "lte": lambda a, b: a <= b,
    "gt": lambda a, b: a > b,
    "gte": lambda a, b: a >= b,
}


@given(
    st.sampled_from(sorted(COMPARE)),
    st.integers(-1000, 1000),
    st.one_of(st.none(), st.integers(-1000, 1000)),
)
def test_a_comparison_filter_keeps_the_records_it_says(op, value, amount):
    # values come from the query string as text
    _, condition = operator_filters("invoices", {f"amount[{op}]": str(value)}, Row)
    expected = amount is not None and COMPARE[op](amount, value)
    assert matches(condition, Entity(amount=amount)) is expected


@given(
    st.sampled_from(["in", "nin"]),
    st.lists(st.integers(-5, 5), min_size=1, max_size=4),
    st.one_of(st.none(), st.integers(-5, 5)),
)
def test_a_membership_filter_takes_a_comma_separated_text(op, values, amount):
    _, condition = operator_filters("invoices", {f"amount[{op}]": ",".join(map(str, values))}, Row)
    inside = amount in values
    assert matches(condition, Entity(amount=amount)) is (inside if op == "in" else not inside)


@given(st.text(max_size=20))
def test_a_value_that_is_not_a_number_is_refused_or_converted(text):
    try:
        _, condition = operator_filters("invoices", {"amount[gte]": text}, Row)
    except InvalidQuery:
        return
    # pydantic accepted it as an integer: the condition holds an int
    assert isinstance(condition["ge"][1], int)


@given(st.sampled_from(["lt", "lte", "gt", "gte"]), st.text(max_size=5))
def test_text_and_booleans_take_no_comparison(op, value):
    for field in ("name", "paid"):
        with pytest.raises(InvalidQuery):
            operator_filters("invoices", {f"{field}[{op}]": value}, Row)


@given(st.from_regex(r"[a-z]{1,10}", fullmatch=True).filter(lambda o: o not in FILTER_OPERATORS))
def test_an_unknown_operator_is_refused(op):
    with pytest.raises(InvalidQuery):
        operator_filters("invoices", {f"amount[{op}]": "1"}, Row)


# ---------------------------------------------------------------- search


@given(st.text())
def test_search_words_are_the_words_or_a_refusal(text):
    words = text.split()
    if len(words) > MAX_WORDS or any(len(w) > MAX_WORD for w in words):
        with pytest.raises(InvalidQuery):
            search_words(text)
    else:
        assert search_words(text) == words


short_text = st.text(st.characters(codec="ascii", exclude_categories=("Cc",)), max_size=12)


@given(st.lists(short_text.filter(str.strip), min_size=1, max_size=3), short_text, short_text)
def test_a_search_keeps_records_holding_every_word_in_some_field(words, name, other):
    words = [w for word in words for w in word.split()]
    condition = search_condition(["name", "other"], words)

    @dataclass
    class Record:
        name: str
        other: str

    expected = all(
        w.casefold() in name.casefold() or w.casefold() in other.casefold() for w in words
    )
    assert matches(condition, Record(name, other)) is expected


def _like(pattern: str, escape: str = "\\") -> re.Pattern[str]:
    """What SQL's LIKE does with ``pattern``, as a regular expression."""
    out, chars = [], iter(pattern)
    for c in chars:
        if c == escape:
            out.append(re.escape(next(chars)))
        elif c == "%":
            out.append(".*")
        elif c == "_":
            out.append(".")
        else:
            out.append(re.escape(c))
    return re.compile("".join(out), re.DOTALL)


like_text = st.text(st.sampled_from("ab%_\\ "), max_size=8)


@given(like_text, like_text)
def test_a_like_pattern_matches_exactly_the_texts_holding_the_search(needle, haystack):
    assert bool(_like(like_pattern(needle)).fullmatch(haystack)) is (needle in haystack)


# ---------------------------------------------------------------- condition language

attr_names = ["subject.id", "subject.role", "resource.owner", "resource.amount", "resource.tags"]
scalars = st.one_of(st.none(), st.booleans(), st.integers(-3, 3), st.sampled_from(["a", "b", ""]))
values = st.one_of(scalars, st.lists(scalars, max_size=3))
operands = st.one_of(values, st.sampled_from(attr_names).map(lambda a: {"attr": a}))

leaves = st.one_of(
    st.builds(
        lambda op, a, b: {op: [a, b]},
        st.sampled_from(["eq", "ne", "lt", "le", "gt", "ge", "in", "nin", "contains", "icontains"]),
        operands,
        operands,
    ),
    st.sampled_from(attr_names).map(lambda a: {"exists": {"attr": a}}),
)
conditions = st.recursive(
    leaves,
    lambda inner: st.one_of(
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"and": cs}),
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"or": cs}),
        inner.map(lambda c: {"not": c}),
    ),
    max_leaves=8,
)
namespaces = (
    st.fixed_dictionaries({"id": scalars, "role": scalars}),
    st.fixed_dictionaries({"owner": scalars, "amount": scalars, "tags": values}),
)


def _env(subject, resource) -> Env:
    return Env(subject=subject, resource=resource)


@given(conditions, *namespaces)
def test_evaluation_never_fails_on_valid_conditions(condition, subject, resource):
    assert evaluate(condition, _env(subject, resource)) in (True, False)


@given(conditions, *namespaces)
def test_partial_evaluation_keeps_the_meaning(condition, subject, resource):
    # the subject is known first; the record comes later (row-level filters)
    residual = partial(condition, Env(subject=subject))
    full = evaluate(condition, _env(subject, resource))
    later = residual if isinstance(residual, bool) else evaluate(residual, Env(resource=resource))
    assert later is full


@given(conditions, namespaces[0])
def test_partial_evaluation_only_leaves_unknown_attributes(condition, subject):
    from resource_engine.authz.conditions import attributes

    residual = partial(condition, Env(subject=subject))
    if not isinstance(residual, bool):
        assert all(a.startswith("resource.") for a in attributes(residual))


booleans_or_conditions = st.one_of(st.booleans(), st.none(), conditions)


def _value(part, env):
    if part is None:
        return True
    return part if isinstance(part, bool) else evaluate(part, env)


@given(st.lists(booleans_or_conditions, max_size=4), *namespaces)
def test_conjunction_is_and(parts, subject, resource):
    env = _env(subject, resource)
    expected = all(_value(p, env) for p in parts)
    assert _value(conjunction(*parts), env) is expected


@given(st.lists(st.one_of(st.booleans(), conditions), max_size=4), *namespaces)
def test_disjunction_is_or(parts, subject, resource):
    env = _env(subject, resource)
    expected = any(_value(p, env) for p in parts)
    assert _value(disjunction(*parts), env) is expected


@given(st.one_of(st.booleans(), conditions), *namespaces)
def test_negation_is_not(part, subject, resource):
    env = _env(subject, resource)
    assert _value(negation(part), env) is (not _value(part, env))


@settings(max_examples=50)
@given(conditions, *namespaces)
def test_an_unknown_namespace_is_never_decided_wrongly(condition, subject, resource):
    known = evaluate(condition, Env(subject=subject))
    if known is not UNKNOWN:
        assert known is evaluate(condition, _env(subject, resource))


# ---------------------------------------------------------------- query engines


@dataclass
class Sale:
    id: int
    name: str | None = None  # lowercase letters: every collation orders them alike
    note: str | None = None  # any case, and LIKE's own characters
    amount: int | None = None


SALE_FIELDS = {
    "name": st.one_of(st.none(), st.text(st.sampled_from("abc"), max_size=3)),
    "note": st.one_of(st.none(), st.text(st.sampled_from("aAbB%_\\ "), max_size=4)),
    "amount": st.one_of(st.none(), st.integers(-3, 3)),
}
sales = st.lists(st.tuples(*SALE_FIELDS.values()), max_size=8).map(
    lambda values: [Sale(i + 1, *v) for i, v in enumerate(values)]
)


@st.composite
def sale_leaves(draw):
    field = draw(st.sampled_from(sorted(SALE_FIELDS)))
    values = SALE_FIELDS[field]
    attr = {"attr": f"resource.{field}"}
    ops = ["eq", "ne", "in", "nin", "exists"]
    if field != "note":
        ops += ["lt", "le", "gt", "ge"]
    if field != "amount":
        ops.append("icontains")
    op = draw(st.sampled_from(ops))
    if op == "exists":
        return {"exists": attr}
    if op in ("in", "nin"):
        return {op: [attr, draw(st.lists(values, max_size=3))]}
    if op == "icontains":
        return {op: [attr, draw(st.text(st.sampled_from("aAbB%_\\ "), max_size=3))]}
    if op in ("eq", "ne"):
        return {op: [attr, draw(values)]}
    return {op: [attr, draw(values.filter(lambda v: v is not None))]}


sale_conditions = st.recursive(
    sale_leaves(),
    lambda inner: st.one_of(
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"and": cs}),
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"or": cs}),
        inner.map(lambda c: {"not": c}),
    ),
    max_leaves=6,
)


def _sqlite(data: list[Sale]):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.execute(
        'CREATE TABLE sales ("id" INTEGER PRIMARY KEY, "name" TEXT, "note" TEXT, "amount" INT)'
    )
    db.executemany(
        "INSERT INTO sales VALUES (?, ?, ?, ?)", [(s.id, s.name, s.note, s.amount) for s in data]
    )
    return db


SQLITE = Dialect("sqlite", paging="limit_offset")


@settings(max_examples=300)
@given(sales, sale_conditions)
# NOT and ne on a row without a value: SQL's unknown, read as false
@example([Sale(1)], {"ne": [{"attr": "resource.amount"}, 0]})
@example([Sale(1)], {"not": {"lt": [{"attr": "resource.amount"}, 0]}})
def test_query_engine_sql_keeps_the_rows_the_condition_keeps_in_memory(data, condition):
    compiler = Compiler(SQLITE)
    where = compiler.condition(condition)
    with closing(_sqlite(data)) as db:
        found = {
            row[0] for row in db.execute(f"SELECT id FROM sales WHERE {where}", compiler.params)
        }
    assert found == {s.id for s in data if matches(condition, s)}, where


@settings(max_examples=200)
@given(
    sales,
    st.lists(
        st.sampled_from(["name", "amount"]).flatmap(lambda f: st.sampled_from([f, f"-{f}"])),
        min_size=1,
        max_size=2,
        unique_by=lambda k: k.lstrip("-"),
    ),
)
def test_query_engine_sql_orders_rows_like_the_in_memory_store(data, order_by):
    import asyncio

    from resource_engine.testing import InMemoryStore

    query = ListQuery(order_by=order_by, limit=100)
    with closing(_sqlite(data)) as db:
        order = Compiler(SQLITE).order(query, "id")
        found = [row[0] for row in db.execute(f"SELECT id FROM sales{order}")]

    async def memory() -> list[int]:
        store = InMemoryStore({"sales": "id"})
        async with store.unit_of_work() as uow:
            for sale in data:
                await uow.repository("sales").add(sale)
            await uow.commit()
        async with store.unit_of_work() as uow:
            return [s.id for s in (await uow.repository("sales").list(query)).items]

    assert found == asyncio.run(memory())
