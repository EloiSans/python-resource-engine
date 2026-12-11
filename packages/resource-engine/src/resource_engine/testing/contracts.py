"""Contract tests that every adapter must pass.

Subclass a contract in your adapter's test suite and provide its fixtures::

    class TestMyRepository(RepositoryContract):
        @pytest.fixture
        def contract_uow_factory(self):
            return my_uow_factory  # serving the resource CONTRACT_RESOURCE

Requires ``pytest`` and ``pytest-asyncio`` (``asyncio_mode = "auto"``).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from resource_engine.application.query import ListQuery
from resource_engine.application.settings import Access, Listing, Versioned
from resource_engine.messaging.envelope import EventEnvelope
from resource_engine.ports.messaging import SupportsInbox, SupportsOutbox

if TYPE_CHECKING:
    from resource_engine.ports.storage import BlobStore

CONTRACT_RESOURCE = "contract_items"


@dataclass
class ContractItem:
    """Entity used by the repository contract. Map it in your adapter's tests."""

    name: str
    rank: int
    group: str = "a"
    id: int | None = None


def contract_envelope(n: int = 0, **overrides: Any) -> EventEnvelope:
    """An event envelope for the contract tests, numbered ``n``."""
    data: dict[str, Any] = {
        "type": "ContractEvent",
        "payload": {"n": n, "amount": "12.50", "text": "àèï €"},
        "occurred_at": datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        "correlation_id": f"corr-{n}",
        "resource": CONTRACT_RESOURCE,
        "key": f"{CONTRACT_RESOURCE}:{n}",
    }
    data.update(overrides)
    return EventEnvelope(**data)


def missing_capabilities(
    uow: Any, *, rollback: bool = False, atomic: bool = False, **query: Any
) -> list[str]:
    """What the unit of work, or its ``CONTRACT_RESOURCE`` repository, declares
    it can't do of what a test needs: undo uncommitted writes (``rollback``:
    a transaction or compensations), keep them private and exact until the
    commit (``atomic``: a real transaction), filter or sort by fields, or page
    to an offset (``filters=``, ``order_by=``, ``offset=``). Empty when it can
    do all of it."""
    from resource_engine.capabilities import capabilities

    caps = capabilities(uow.repository(CONTRACT_RESOURCE), uow)
    missing: list[str] = []
    # "partition" stores buffer writes until the commit: they undo and stay
    # private like a transaction (only a commit across partitions isn't atomic)
    undoes = ("unit_of_work", "partition", "compensated")
    private = ("unit_of_work", "partition")
    if (atomic and caps.transaction_scope not in private) or (
        rollback and caps.transaction_scope not in undoes
    ):
        missing.append(f"transaction_scope={caps.transaction_scope!r}")
    if caps.filterable is not None:
        missing += [
            f"filterable lacks {f!r}" for f in query.get("filters", ()) if f not in caps.filterable
        ]
    if caps.sortable is not None:
        missing += [
            f"sortable lacks {o.lstrip('-')!r}"
            for o in query.get("order_by", ())
            if o.lstrip("-") not in caps.sortable
        ]
    if caps.max_offset is not None and query.get("offset", 0) > caps.max_offset:
        missing.append(f"max_offset={caps.max_offset}")
    return missing


def require_capability(uow: Any, **needs: Any) -> None:
    """Skip the running test, naming what the adapter declares it lacks
    (see ``missing_capabilities``)."""
    missing = missing_capabilities(uow, **needs)
    if missing:
        pytest.skip("the adapter declares " + ", ".join(missing))


class UnitOfWorkContract:
    """Commit and rollback. Rollback cases are skipped, by name, for units of
    work that declare they can't undo writes (``transaction_scope="none"``,
    remote APIs); cases that need writes kept private until the commit also
    for ``"compensated"`` (``CompositeStore`` over a remote store).

    Entities are only guaranteed usable inside the unit of work that loaded
    them (SQLAlchemy expires them when it ends without a commit): the engine
    reads what it needs before leaving, and so do these tests."""

    @pytest.fixture
    def contract_uow_factory(self) -> Callable[[], Any]:
        """Override: a factory of units of work serving ``CONTRACT_RESOURCE``."""
        raise NotImplementedError("Provide a unit of work factory serving CONTRACT_RESOURCE")

    async def _transactional(self, factory: Callable[[], Any], *, atomic: bool = False) -> None:
        async with factory() as uow:
            require_capability(uow, rollback=True, atomic=atomic)

    async def test_commit_makes_changes_visible(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            item = await uow.repository(CONTRACT_RESOURCE).add(ContractItem("a", 1))
            await uow.commit()
        async with contract_uow_factory() as uow:
            assert await uow.repository(CONTRACT_RESOURCE).get(item.id) is not None

    async def test_leaving_without_commit_rolls_back(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._transactional(contract_uow_factory)
        async with contract_uow_factory() as uow:
            item = await uow.repository(CONTRACT_RESOURCE).add(ContractItem("a", 1))
            item_id = item.id
        async with contract_uow_factory() as uow:
            assert await uow.repository(CONTRACT_RESOURCE).get(item_id) is None

    async def test_exception_rolls_back(self, contract_uow_factory: Callable[[], Any]) -> None:
        await self._transactional(contract_uow_factory)
        item_id = None
        with pytest.raises(RuntimeError):
            async with contract_uow_factory() as uow:
                item = await uow.repository(CONTRACT_RESOURCE).add(ContractItem("a", 1))
                item_id = item.id
                raise RuntimeError("boom")
        async with contract_uow_factory() as uow:
            assert await uow.repository(CONTRACT_RESOURCE).get(item_id) is None


class RepositoryContract(UnitOfWorkContract):
    """Contract of a repository: create, read, list, update and delete through a unit of work."""

    async def _seed(self, factory: Callable[[], Any]) -> list[ContractItem]:
        async with factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            items = [
                await repo.add(ContractItem(name, rank, group))
                for name, rank, group in [("c", 3, "a"), ("a", 1, "b"), ("b", 2, "a")]
            ]
            await uow.commit()
        return items

    async def test_add_assigns_distinct_ids(self, contract_uow_factory: Callable[[], Any]) -> None:
        items = await self._seed(contract_uow_factory)
        ids = [i.id for i in items]
        assert None not in ids and len(set(ids)) == 3

    async def test_get_missing_returns_none(self, contract_uow_factory: Callable[[], Any]) -> None:
        async with contract_uow_factory() as uow:
            assert await uow.repository(CONTRACT_RESOURCE).get(999_999) is None

    async def test_update_and_delete(self, contract_uow_factory: Callable[[], Any]) -> None:
        item = (await self._seed(contract_uow_factory))[0]
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            loaded = await repo.get(item.id)
            loaded.name = "renamed"
            await repo.update(loaded)
            await uow.commit()
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            loaded = await repo.get(item.id)
            assert loaded.name == "renamed"
            await repo.delete(loaded)
            await uow.commit()
        async with contract_uow_factory() as uow:
            assert await uow.repository(CONTRACT_RESOURCE).get(item.id) is None

    async def test_list_filters_orders_and_pages(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._seed(contract_uow_factory)
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            page = await repo.list(ListQuery(order_by=["rank"]))
            assert [i.name for i in page.items] == ["a", "b", "c"] and page.total == 3
            page = await repo.list(ListQuery(order_by=["-rank"], limit=2, offset=1))
            assert [i.name for i in page.items] == ["b", "a"] and page.total == 3
            page = await repo.list(ListQuery(filters={"group": "a"}, order_by=["name"]))
            assert [i.name for i in page.items] == ["b", "c"] and page.total == 2

    async def _many(self, factory: Callable[[], Any]) -> list[ContractItem]:
        rows = [("e", 2, "b"), ("a", 1, "a"), ("d", 2, "a"), ("b", 3, "b"), ("c", 2, "a")]
        async with factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            items = [await repo.add(ContractItem(n, r, g)) for n, r, g in rows]
            await uow.commit()
        return items

    async def test_paging_walks_every_record_once(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        """Pages cover every record exactly once, also when the sort has ties
        (``rank``, ``group``) or there is no sort at all: the adapter must make
        the order total (SQL: the primary key last). 120 records, half of them
        rewritten so the stored order differs from the id order, in pages of 7.
        Sorts the adapter declares it can't run are left out, by name."""
        from resource_engine.capabilities import capabilities

        async with contract_uow_factory() as uow:  # commits no bigger than max_writes
            batch = capabilities(uow.repository(CONTRACT_RESOURCE), uow).max_writes or 120
        every: list[Any] = []
        for start in range(0, 120, batch):
            async with contract_uow_factory() as uow:
                repo = uow.repository(CONTRACT_RESOURCE)
                for i in range(start, min(start + batch, 120)):
                    item = await repo.add(ContractItem(f"n{i:03}", i % 3, "ab"[(i * 7) % 2]))
                    every.append(item.id)
                await uow.commit()
        every.sort()
        rewrite = every[::2]
        for start in range(0, len(rewrite), batch):
            async with contract_uow_factory() as uow:
                repo = uow.repository(CONTRACT_RESOURCE)
                for item_id in rewrite[start : start + batch]:
                    loaded = await repo.get(item_id)
                    loaded.name += "x"
                    await repo.update(loaded)
                await uow.commit()
        walked, skipped = 0, []
        for order in ([], ["rank"], ["group"], ["-rank"], ["group", "-rank"]):
            async with contract_uow_factory() as uow:
                missing = missing_capabilities(uow, order_by=order, offset=119)
                if missing:
                    skipped += missing
                    continue
                repo = uow.repository(CONTRACT_RESOURCE)
                seen: list[Any] = []
                for offset in range(0, 120, 7):
                    page = await repo.list(ListQuery(order_by=order, limit=7, offset=offset))
                    assert page.total == 120, order
                    seen += [i.id for i in page.items]
            walked += 1
            assert sorted(seen) == every, f"order {order}: {len(set(seen))} distinct of 120"
        if not walked:
            pytest.skip("the adapter declares " + ", ".join(dict.fromkeys(skipped)))

    async def test_ordering_by_several_fields(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._many(contract_uow_factory)
        async with contract_uow_factory() as uow:
            require_capability(uow, order_by=["group", "-rank", "name"])
            page = await uow.repository(CONTRACT_RESOURCE).list(
                ListQuery(order_by=["group", "-rank", "name"])
            )
            assert [i.name for i in page.items] == ["c", "d", "a", "b", "e"]

    async def test_filters_combine_and_pages_past_the_end_are_empty(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._many(contract_uow_factory)
        async with contract_uow_factory() as uow:
            require_capability(uow, filters=["group", "rank"], order_by=["name"], offset=10)
            repo = uow.repository(CONTRACT_RESOURCE)
            page = await repo.list(ListQuery(filters={"group": "a", "rank": 2}, order_by=["name"]))
            assert [i.name for i in page.items] == ["c", "d"] and page.total == 2
            none = await repo.list(ListQuery(filters={"group": "zz"}))
            assert none.items == [] and none.total == 0
            past = await repo.list(ListQuery(order_by=["name"], offset=10, limit=5))
            assert past.items == [] and past.total == 5

    async def test_values_round_trip(self, contract_uow_factory: Callable[[], Any]) -> None:
        async with contract_uow_factory() as uow:
            item = await uow.repository(CONTRACT_RESOURCE).add(ContractItem("àèï € 漢字", -7, "ç"))
            await uow.commit()
        async with contract_uow_factory() as uow:
            loaded = await uow.repository(CONTRACT_RESOURCE).get(item.id)
            assert (loaded.name, loaded.rank, loaded.group) == ("àèï € 漢字", -7, "ç")

    async def test_a_rolled_back_update_leaves_the_record(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._transactional(contract_uow_factory)
        item = (await self._seed(contract_uow_factory))[0]
        name = item.name
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            loaded = await repo.get(item.id)
            loaded.name = "not saved"
            await repo.update(loaded)
        async with contract_uow_factory() as uow:
            stored = await uow.repository(CONTRACT_RESOURCE).get(item.id)
            assert stored is not None and stored.name == name

    async def test_a_rolled_back_delete_keeps_the_record_and_its_id(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._transactional(contract_uow_factory, atomic=True)
        item = (await self._seed(contract_uow_factory))[0]
        with pytest.raises(RuntimeError):
            async with contract_uow_factory() as uow:
                repo = uow.repository(CONTRACT_RESOURCE)
                await repo.delete(await repo.get(item.id))
                raise RuntimeError("boom")
        async with contract_uow_factory() as uow:
            assert await uow.repository(CONTRACT_RESOURCE).get(item.id) is not None

    async def test_uncommitted_writes_stay_private(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._transactional(contract_uow_factory, atomic=True)
        async with contract_uow_factory() as writer:
            await writer.repository(CONTRACT_RESOURCE).add(ContractItem("draft", 1))
            async with contract_uow_factory() as reader:
                page = await reader.repository(CONTRACT_RESOURCE).list(ListQuery())
                assert "draft" not in [i.name for i in page.items]

    async def test_concurrent_units_of_work_get_distinct_ids(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async def add(n: int) -> Any:
            async with contract_uow_factory() as uow:
                item = await uow.repository(CONTRACT_RESOURCE).add(ContractItem(f"n{n}", n))
                await uow.commit()
                return item.id

        ids = await asyncio.gather(*(add(n) for n in range(8)))
        assert None not in ids and len(set(ids)) == 8
        async with contract_uow_factory() as uow:
            assert (await uow.repository(CONTRACT_RESOURCE).list(ListQuery(limit=50))).total == 8


#: The rows ``ReadOnlyRepositoryContract`` expects: ids 1-40, ties in ``rank``
#: (0-2) and ``group`` (a, b), one non-ASCII name. Load them into the store.
CONTRACT_ROWS: list[dict[str, Any]] = [
    {
        "id": i,
        "name": "àèï € 漢字" if i == 40 else f"n{i:02}",
        "rank": i % 3,
        "group": "ab"[(i * 7) % 2],
    }
    for i in range(1, 41)
]


class ReadOnlyRepositoryContract:
    """Reads of stores that only serve them (query engines, views): ``get``,
    filters, sorting and paging over ``CONTRACT_ROWS``, which the adapter's
    tests load first. Paging must see every record once also when the sort has
    ties: the store makes the order total (the id last)."""

    @pytest.fixture
    def contract_uow_factory(self) -> Callable[[], Any]:
        """Override: a factory of units of work serving ``CONTRACT_RESOURCE`` over
        ``CONTRACT_ROWS``."""
        raise NotImplementedError(
            "Provide a unit of work factory serving CONTRACT_RESOURCE over CONTRACT_ROWS"
        )

    async def test_get_reads_a_record_and_misses_none(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            row = await repo.get(40)
            assert (row.id, row.name, row.rank, row.group) == (40, "àèï € 漢字", 1, "a")
            assert await repo.get(999_999) is None

    async def test_filters_and_counts(self, contract_uow_factory: Callable[[], Any]) -> None:
        expected = sorted(r["id"] for r in CONTRACT_ROWS if r["group"] == "a" and r["rank"] == 2)
        async with contract_uow_factory() as uow:
            require_capability(uow, filters=["group", "rank"], order_by=["id"])
            page = await uow.repository(CONTRACT_RESOURCE).list(
                ListQuery(filters={"group": "a", "rank": 2}, order_by=["id"], limit=50)
            )
            assert [r.id for r in page.items] == expected and page.total == len(expected)

    async def test_ordering_by_several_fields(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        expected = [
            r["id"] for r in sorted(CONTRACT_ROWS, key=lambda r: (r["group"], -r["rank"], r["id"]))
        ]
        async with contract_uow_factory() as uow:
            require_capability(uow, order_by=["group", "-rank", "id"])
            page = await uow.repository(CONTRACT_RESOURCE).list(
                ListQuery(order_by=["group", "-rank", "id"], limit=50)
            )
            assert [r.id for r in page.items] == expected

    async def test_paging_walks_every_record_once(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        walked, skipped = 0, []
        for order in ([], ["rank"], ["group"], ["-rank"], ["group", "-rank"]):
            async with contract_uow_factory() as uow:
                missing = missing_capabilities(uow, order_by=order, offset=39)
                if missing:
                    skipped += missing
                    continue
                repo = uow.repository(CONTRACT_RESOURCE)
                seen: list[Any] = []
                for offset in range(0, 40, 7):
                    page = await repo.list(ListQuery(order_by=order, limit=7, offset=offset))
                    assert page.total == 40, order
                    seen += [r.id for r in page.items]
            walked += 1
            assert sorted(seen) == list(range(1, 41)), f"order {order}: {len(set(seen))} of 40"
        if not walked:
            pytest.skip("the adapter declares " + ", ".join(dict.fromkeys(skipped)))

    async def test_icontains_ignores_case(self, contract_uow_factory: Callable[[], Any]) -> None:
        from resource_engine.errors import ConditionNotSupported

        expected = sorted(r["id"] for r in CONTRACT_ROWS if "n0" in r["name"].lower())
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            for word in ("N0", "n0"):
                condition = {"icontains": [{"attr": "resource.name"}, word]}
                try:
                    page = await repo.list(ListQuery(condition=condition, limit=50))
                except ConditionNotSupported as exc:
                    pytest.skip(f"the adapter refuses icontains: {exc}")
                assert sorted(r.id for r in page.items) == expected and page.total == 9
            none = {"icontains": [{"attr": "resource.name"}, "%"]}  # not a wildcard
            assert (await repo.list(ListQuery(condition=none))).total == 0

    async def test_pages_past_the_end_are_empty(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            require_capability(uow, offset=100)
            page = await uow.repository(CONTRACT_RESOURCE).list(ListQuery(offset=100, limit=5))
            assert page.items == [] and page.total == 40


class OutboxContract:
    """Contract of a transactional outbox: events added in a unit of work are kept, read in order
    and marked published."""

    @pytest.fixture
    def contract_uow_factory(self) -> Callable[[], Any]:
        """Override: a factory of units of work with ``outbox()``."""
        raise NotImplementedError("Provide a unit of work factory whose units have outbox()")

    async def _pending(self, factory: Callable[[], Any], limit: int = 100) -> list[Any]:
        async with factory() as uow:
            pending: list[Any] = await uow.outbox().pending(limit)
            return pending

    async def test_unit_of_work_supports_outbox(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            assert isinstance(uow, SupportsOutbox)

    async def test_committed_messages_are_pending_in_order(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        envelopes = [contract_envelope(n) for n in range(5)]
        async with contract_uow_factory() as uow:
            await uow.outbox().add(envelopes[:3])
            await uow.outbox().add(envelopes[3:])
            await uow.commit()
        pending = await self._pending(contract_uow_factory)
        assert [r.envelope.id for r in pending] == [e.id for e in envelopes]
        assert pending[0].envelope == envelopes[0]
        assert [r.envelope.id for r in await self._pending(contract_uow_factory, 2)] == [
            e.id for e in envelopes[:2]
        ]

    async def test_rolled_back_messages_are_discarded(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            await uow.outbox().add([contract_envelope(1)])
        assert await self._pending(contract_uow_factory) == []

    async def test_mark_published_and_failed(self, contract_uow_factory: Callable[[], Any]) -> None:
        a, b = contract_envelope(1), contract_envelope(2)
        async with contract_uow_factory() as uow:
            await uow.outbox().add([a, b])
            await uow.commit()
        async with contract_uow_factory() as uow:
            await uow.outbox().mark_published([a.id])
            await uow.outbox().mark_failed([b.id], "broker down")
            await uow.commit()
        (record,) = await self._pending(contract_uow_factory)
        assert record.envelope.id == b.id
        assert record.attempts == 1 and record.last_error == "broker down"

    async def test_purge_published_keeps_pending_and_recent(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        envelopes = [contract_envelope(n) for n in range(4)]
        async with contract_uow_factory() as uow:
            await uow.outbox().add(envelopes)
            await uow.commit()
        async with contract_uow_factory() as uow:
            await uow.outbox().mark_published([e.id for e in envelopes[:3]])
            await uow.commit()
        past = datetime.now(UTC) - timedelta(minutes=5)
        future = datetime.now(UTC) + timedelta(minutes=5)
        async with contract_uow_factory() as uow:
            assert await uow.outbox().purge_published(past, 100) == 0
            assert await uow.outbox().purge_published(future, 2) == 2
            assert await uow.outbox().purge_published(future, 100) == 1
            await uow.commit()
        (record,) = await self._pending(contract_uow_factory)
        assert record.envelope.id == envelopes[3].id

    async def test_inspect_and_requeue(self, contract_uow_factory: Callable[[], Any]) -> None:
        from resource_engine.ports.messaging import InspectableOutbox

        a, b = contract_envelope(1), contract_envelope(2)
        async with contract_uow_factory() as uow:
            if not isinstance(uow.outbox(), InspectableOutbox):
                pytest.skip("this outbox can't be inspected (optional)")
            await uow.outbox().add([a, b])
            await uow.commit()
        async with contract_uow_factory() as uow:
            await uow.outbox().mark_published([a.id])
            await uow.outbox().mark_failed([b.id], "broker down")
            await uow.commit()
        async with contract_uow_factory() as uow:
            outbox = uow.outbox()
            [waiting] = await outbox.unpublished(10)
            assert waiting.envelope.id == b.id and waiting.last_error == "broker down"
            sent = await outbox.get(a.id)
            assert sent is not None and sent.published and sent.published_at is not None
            assert await outbox.get("missing") is None
            assert await outbox.requeue([a.id, b.id, "missing"]) == 2
            await uow.commit()
        records = await self._pending(contract_uow_factory)
        assert {r.envelope.id for r in records} == {a.id, b.id}
        assert all(r.attempts == 0 and r.last_error is None for r in records)


type Receive = Callable[[int], Awaitable[list[EventEnvelope]]]


class MessagePublisherContract:
    """Round-trip through a real or emulated broker.

    Fixtures:
        message_publisher: the ``MessagePublisher`` under test.
        receive: ``async (expected_count) -> list[EventEnvelope]`` reading back from
            the destination (e.g. the queue subscribed to a topic). It should wait
            until ``expected_count`` messages arrive or a timeout elapses.
    """

    @pytest.fixture
    def message_publisher(self) -> Any:
        """Override: the publisher under test."""
        raise NotImplementedError

    @pytest.fixture
    def receive(self) -> Receive:
        """Override: reads up to ``n`` envelopes back from the broker."""
        raise NotImplementedError

    async def test_round_trip_preserves_envelope(
        self, message_publisher: Any, receive: Any
    ) -> None:
        sent = contract_envelope(7)
        await message_publisher.publish([sent])
        (got,) = await receive(1)
        assert got == sent

    async def test_batches_larger_than_broker_limits(
        self, message_publisher: Any, receive: Any
    ) -> None:
        sent = [contract_envelope(n) for n in range(25)]
        await message_publisher.publish(sent)
        got = await receive(25)
        assert sorted(e.id for e in got) == sorted(e.id for e in sent)

    async def test_empty_publish_is_a_no_op(self, message_publisher: Any, receive: Any) -> None:
        await message_publisher.publish([])
        await asyncio.sleep(0)


class InboxContract:
    """Contract of an inbox: which message ids a consumer already processed, written in its unit
    of work."""

    @pytest.fixture
    def contract_uow_factory(self) -> Callable[[], Any]:
        """Override: a factory of units of work with ``inbox()``."""
        raise NotImplementedError("Provide a unit of work factory whose units have inbox()")

    async def _processed(
        self, factory: Callable[[], Any], consumer: str, ids: list[str]
    ) -> set[str]:
        async with factory() as uow:
            processed: set[str] = await uow.inbox().processed(consumer, ids)
            return processed

    async def test_unit_of_work_supports_inbox(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            assert isinstance(uow, SupportsInbox)

    async def test_marks_are_per_consumer_and_committed(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            await uow.inbox().mark_processed("billing", ["m1", "m2"])
            await uow.commit()
        assert await self._processed(contract_uow_factory, "billing", ["m1", "m3"]) == {"m1"}
        assert await self._processed(contract_uow_factory, "audit", ["m1"]) == set()

    async def test_rolled_back_marks_are_discarded(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            await uow.inbox().mark_processed("billing", ["m9"])
        assert await self._processed(contract_uow_factory, "billing", ["m9"]) == set()

    async def test_purge_deletes_old_marks_in_batches(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            await uow.inbox().mark_processed("billing", ["p1", "p2"])
            await uow.inbox().mark_processed("audit", ["p1"])
            await uow.commit()
        past = datetime.now(UTC) - timedelta(minutes=5)
        future = datetime.now(UTC) + timedelta(minutes=5)
        async with contract_uow_factory() as uow:
            assert await uow.inbox().purge(past, 100) == 0
            assert await uow.inbox().purge(future, 2) == 2
            await uow.commit()
        remaining = await self._processed(contract_uow_factory, "billing", ["p1", "p2"])
        remaining |= {
            f"audit:{i}" for i in await self._processed(contract_uow_factory, "audit", ["p1"])
        }
        assert len(remaining) == 1
        async with contract_uow_factory() as uow:
            assert await uow.inbox().purge(future, 100) == 1
            await uow.commit()


type Send = Callable[[list[EventEnvelope]], Awaitable[None]]


async def drain(source: Any, expected: int, *, timeout: float = 10.0) -> list[Any]:
    """Receive until ``expected`` messages arrived (or ``timeout``); for broker tests."""
    got: list[Any] = []
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while len(got) < expected and loop.time() < deadline:
        got += await source.receive(min(10, expected - len(got)), 1.0)
    return got


class MessageSourceContract:
    """Behaviour of a ``MessageSource`` against a real or emulated broker.

    Fixtures:
        message_source: the source under test, reading from an empty destination.
        send: ``async (envelopes) -> None`` putting envelopes on that destination
            (usually the matching publisher).
    """

    @pytest.fixture
    def message_source(self) -> Any:
        """Override: the source under test."""
        raise NotImplementedError

    @pytest.fixture
    def send(self) -> Send:
        """Override: puts envelopes on the queue the source reads."""
        raise NotImplementedError

    async def test_receive_decodes_envelopes(self, message_source: Any, send: Any) -> None:
        sent = [contract_envelope(n) for n in range(3)]
        await send(sent)
        got = await drain(message_source, 3)
        assert sorted((m.envelope for m in got), key=lambda e: e.id) == sorted(
            sent, key=lambda e: e.id
        )
        assert all(m.delivery_count in (1, None) for m in got)
        await message_source.ack(got)

    async def test_acked_messages_are_not_redelivered(self, message_source: Any, send: Any) -> None:
        await send([contract_envelope(1)])
        got = await drain(message_source, 1)
        await message_source.ack(got)
        assert await message_source.receive(10, 1.0) == []

    async def test_retried_messages_come_back(self, message_source: Any, send: Any) -> None:
        sent = contract_envelope(2)
        await send([sent])
        (first,) = await drain(message_source, 1)
        await message_source.retry([first], 0)
        (again,) = await drain(message_source, 1)
        assert again.envelope == sent
        if first.delivery_count is not None and again.delivery_count is not None:
            assert again.delivery_count == first.delivery_count + 1
        await message_source.ack([again])

    async def test_empty_receive_returns_within_wait(self, message_source: Any) -> None:
        loop = asyncio.get_running_loop()
        start = loop.time()
        assert await message_source.receive(10, 1.0) == []
        assert loop.time() - start < 5


class BlobStoreContract:
    """Behaviour of a ``BlobStore`` (and ``SupportsPresignedUrls`` when provided).

    Fixtures:
        blob_store: the store under test, on an empty bucket/prefix.
        presigned_client: ``(upload, download)`` coroutines performing the client
            side of presigned requests (``httpx`` for real stores). Return ``None``
            to skip the presigned tests.
    """

    @pytest.fixture
    def blob_store(self) -> Any:
        """Override: the store under test."""
        raise NotImplementedError

    @pytest.fixture
    def presigned_client(self) -> Any:
        """Override for stores with presigned URLs: an HTTP client that can reach them (``None``:
        skip those tests)."""
        return None

    async def test_put_head_open_round_trip(self, blob_store: BlobStore) -> None:
        import hashlib

        data = b"%PDF-1.7 " + bytes(range(256)) * 100
        info = await blob_store.put("a/b/1", data, content_type="application/pdf")
        assert info.size == len(data) and info.sha256 == hashlib.sha256(data).hexdigest()
        head = await blob_store.head("a/b/1")
        assert head is not None and head.size == len(data)
        assert b"".join([c async for c in blob_store.open("a/b/1")]) == data

    async def test_streamed_put(self, blob_store: BlobStore) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            for n in range(5):
                yield bytes([n]) * 1000

        info = await blob_store.put("streamed", chunks(), content_type="application/octet-stream")
        assert info.size == 5000

    async def test_max_bytes_aborts_without_leaving_an_object(self, blob_store: BlobStore) -> None:
        from resource_engine.errors import DocumentTooLarge

        with pytest.raises(DocumentTooLarge):
            await blob_store.put("big", b"x" * 2000, content_type="text/plain", max_bytes=1000)
        assert await blob_store.head("big") is None

    async def test_missing_and_delete(self, blob_store: BlobStore) -> None:
        from resource_engine.errors import BlobNotFound

        assert await blob_store.head("missing") is None
        with pytest.raises(BlobNotFound):
            async for _ in blob_store.open("missing"):
                pass
        await blob_store.put("gone", b"1", content_type="text/plain")
        await blob_store.delete(["gone", "never-existed"])
        assert await blob_store.head("gone") is None

    async def test_list_by_prefix(self, blob_store: BlobStore) -> None:
        for key in ("p/1", "p/2", "q/1"):
            await blob_store.put(key, b"x", content_type="text/plain")
        assert sorted([i.key async for i in blob_store.list("p/")]) == ["p/1", "p/2"]

    async def test_presigned_upload_and_download(
        self, blob_store: BlobStore, presigned_client: Any
    ) -> None:
        from datetime import timedelta

        from resource_engine.ports.storage import SupportsPresignedUrls

        if presigned_client is None or not isinstance(blob_store, SupportsPresignedUrls):
            pytest.skip("store has no presigned URLs")
        upload, download = presigned_client
        put = await blob_store.presign_put(
            "direct/1", content_type="text/plain", expires=timedelta(minutes=5)
        )
        await upload(put, b"uploaded directly")
        head = await blob_store.head("direct/1")
        assert head is not None and head.size == len(b"uploaded directly")
        get = await blob_store.presign_get(
            "direct/1", expires=timedelta(minutes=5), download_name="nota.txt"
        )
        assert await download(get) == b"uploaded directly"


class ConditionContract(RepositoryContract):
    """Row filters (``ListQuery.condition``) for repositories with
    ``supports_conditions = True``."""

    async def test_supports_conditions(self, contract_uow_factory: Callable[[], Any]) -> None:
        async with contract_uow_factory() as uow:
            assert getattr(uow.repository(CONTRACT_RESOURCE), "supports_conditions", False)

    async def test_condition_filters_and_counts(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._seed(contract_uow_factory)
        cases = [
            ({"eq": [{"attr": "resource.group"}, "a"]}, ["b", "c"]),
            ({"lt": [{"attr": "resource.rank"}, 3]}, ["a", "b"]),
            ({"in": [{"attr": "resource.name"}, ["a", "c"]]}, ["a", "c"]),
            ({"nin": [{"attr": "resource.name"}, ["a"]]}, ["b", "c"]),
            (
                {
                    "or": [
                        {"eq": [{"attr": "resource.group"}, "b"]},
                        {
                            "and": [
                                {"ge": [{"attr": "resource.rank"}, 3]},
                                {"not": {"eq": [{"attr": "resource.name"}, "x"]}},
                            ]
                        },
                    ]
                },
                ["a", "c"],
            ),
            (False, []),
        ]
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            for condition, names in cases:
                page = await repo.list(ListQuery(order_by=["name"], condition=condition))
                assert [i.name for i in page.items] == names, condition
                assert page.total == len(names)
            page = await repo.list(
                ListQuery(filters={"group": "a"}, condition={"gt": [{"attr": "resource.rank"}, 2]})
            )
            assert [i.name for i in page.items] == ["c"]

    async def test_icontains_ignores_case_and_wildcards(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        """``icontains`` (searches): the text, case ignored; ``%``, ``_`` and
        backslashes are themselves, never wildcards. A store that can't do it
        refuses with ``ConditionNotSupported``, and the case is skipped."""
        from resource_engine.errors import ConditionNotSupported

        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            for name in ("Mariana", "ANA puig", "50% off", "a_b", "x\\y", "plain"):
                await repo.add(ContractItem(name, 1))
            await uow.commit()

        def text(word: str) -> Any:
            return {"icontains": [{"attr": "resource.name"}, word]}

        cases = [
            (text("ana"), ["ANA puig", "Mariana"]),
            (text("%"), ["50% off"]),
            (text("_"), ["a_b"]),
            (text("\\"), ["x\\y"]),
            (text("zz"), []),
            ({"and": [text("an"), text("PUIG")]}, ["ANA puig"]),
        ]
        async with contract_uow_factory() as uow:
            repo = uow.repository(CONTRACT_RESOURCE)
            for condition, names in cases:
                try:
                    page = await repo.list(ListQuery(order_by=["name"], condition=condition))
                except ConditionNotSupported as exc:
                    pytest.skip(f"the adapter refuses icontains: {exc}")
                assert sorted(i.name for i in page.items) == sorted(names), condition
                assert page.total == len(names)


CONTRACT_VERSIONED = "contract_versioned"


@dataclass
class ContractVersioned:
    """Entity of ``VersionContract``: a resource with ``concurrency = Versioned("version")``."""

    name: str
    version: int = 1
    id: int | None = None


def contract_registry() -> Any:
    """A registry with the contract resources (``CONTRACT_RESOURCE`` and
    ``CONTRACT_VERSIONED``), for adapters that read models from it."""
    from pydantic import BaseModel

    from resource_engine.application.registry import ResourceRegistry
    from resource_engine.application.resource import Resource

    class _In(BaseModel):
        name: str

    class ItemResource(Resource):
        name = CONTRACT_RESOURCE
        model = ContractItem
        schemas = {"create": _In}

    class VersionedResource(Resource):
        name = CONTRACT_VERSIONED
        model = ContractVersioned
        schemas = {"create": _In}
        concurrency = Versioned("version")

    registry = ResourceRegistry()
    registry.register(ItemResource)
    registry.register(VersionedResource)
    return registry


class VersionContract:
    """Compare-and-set writes (``supports_versions = True``): of two units of
    work updating the same version, one commits and the other fails with
    ``VersionConflict``, at the write or at commit. Serve ``CONTRACT_VERSIONED``."""

    @pytest.fixture
    def contract_uow_factory(self) -> Callable[[], Any]:
        """Override: a factory of units of work serving ``CONTRACT_VERSIONED``."""
        raise NotImplementedError("Provide a unit of work factory serving CONTRACT_VERSIONED")

    async def _seed(self, factory: Callable[[], Any]) -> ContractVersioned:
        async with factory() as uow:
            item: ContractVersioned = await uow.repository(CONTRACT_VERSIONED).add(
                ContractVersioned("a")
            )
            await uow.commit()
        return item

    async def test_racing_updates_one_wins(self, contract_uow_factory: Callable[[], Any]) -> None:
        from resource_engine.errors import VersionConflict

        item = await self._seed(contract_uow_factory)
        async with contract_uow_factory() as first, contract_uow_factory() as second:
            mine = await first.repository(CONTRACT_VERSIONED).get(item.id)
            theirs = await second.repository(CONTRACT_VERSIONED).get(item.id)
            mine.name, theirs.name = "mine", "theirs"
            await first.repository(CONTRACT_VERSIONED).update(mine, expected_version=1)
            await first.commit()
            with pytest.raises(VersionConflict):
                await second.repository(CONTRACT_VERSIONED).update(theirs, expected_version=1)
                await second.commit()
        async with contract_uow_factory() as uow:
            stored = await uow.repository(CONTRACT_VERSIONED).get(item.id)
            assert stored.name == "mine" and stored.version == 2

    async def test_stale_delete_fails(self, contract_uow_factory: Callable[[], Any]) -> None:
        from resource_engine.errors import VersionConflict

        item = await self._seed(contract_uow_factory)
        async with contract_uow_factory() as uow:
            loaded = await uow.repository(CONTRACT_VERSIONED).get(item.id)
            await uow.repository(CONTRACT_VERSIONED).update(loaded, expected_version=1)
            await uow.commit()
        with pytest.raises(VersionConflict):
            async with contract_uow_factory() as uow:
                await uow.repository(CONTRACT_VERSIONED).delete(loaded, expected_version=1)
                await uow.commit()
        async with contract_uow_factory() as uow:
            assert await uow.repository(CONTRACT_VERSIONED).get(item.id) is not None


# ------------------------------------------------------------- authorizers

CONTRACT_DOCS = "contract_docs"


@dataclass
class ContractDoc:
    """Entity of the authorizer contract (in memory: no mapping needed)."""

    title: str
    owner: str
    secret: str | None = None
    id: int | None = None


def contract_principals() -> dict[str, Any]:
    """``ann`` (roles writer, auditor), ``bob`` (writer) and ``eve`` (none)."""
    from resource_engine.ports.identity import Principal

    return {
        name: Principal(subject=name, issuer="idp", roles=frozenset(roles))
        for name, roles in {
            "ann": {"writer", "auditor"},
            "bob": {"writer"},
            "eve": set(),
        }.items()
    }


class AuthorizerContract:
    """What a ``PolicyEngine`` must decide, through ``EngineAuthorizer``.

    Provide ``contract_engine``: an engine configured with these rules for the
    ``contract_docs`` resource (type ``ContractDoc``, id field ``id``)::

        contract_docs:get, :list, :update  when resource.owner == subject.id
        contract_docs:create               for role "writer"
        contract_docs:read:secret          for role "auditor" (secret is restricted in code)
        anything else                      denied; anonymous callers denied

    Engines that need relationship data (OpenFGA) override
    ``contract_record_created`` to write it.
    """

    @pytest.fixture
    def contract_engine(self) -> Any:
        """Override: the ``PolicyEngine`` under test, implementing the contract rules."""
        raise NotImplementedError("Provide a PolicyEngine implementing the contract rules")

    async def contract_record_created(self, engine: Any, doc: ContractDoc) -> None:
        """Called after each seeded record (e.g. write relationship tuples)."""

    @pytest.fixture
    async def contract_manager(self, contract_engine: Any) -> Any:
        """A manager over the contract resources, authorized through ``contract_engine``."""
        from pydantic import BaseModel, ConfigDict

        from resource_engine.application.manager import ResourceManager
        from resource_engine.application.registry import ResourceRegistry
        from resource_engine.application.resource import Resource
        from resource_engine.authz.external import EngineAuthorizer
        from resource_engine.testing.memory import InMemoryStore

        class DocIn(BaseModel):
            title: str
            owner: str
            secret: str | None = None

        class DocPatch(BaseModel):
            title: str | None = None

        class DocOut(DocIn):
            model_config = ConfigDict(from_attributes=True)
            id: int

        class ContractDocResource(Resource):
            name = CONTRACT_DOCS
            model = ContractDoc
            schemas = {"create": DocIn, "update": DocPatch, "read": DocOut}
            operations = ["list", "get", "create", "update"]
            access = Access(restricted_fields=["secret"])

        registry = ResourceRegistry()
        registry.register(ContractDocResource)
        store = InMemoryStore.from_registry(registry)
        return ResourceManager(
            registry, store.unit_of_work, authorizer=EngineAuthorizer(contract_engine)
        )

    async def _seed(self, manager: Any, engine: Any) -> dict[str, Any]:
        from resource_engine.authz.base import system_principal

        people = contract_principals()
        docs = {}
        for name in ("ann", "bob"):
            doc = await manager.create(
                CONTRACT_DOCS,
                {"title": f"{name}'s", "owner": people[name].id, "secret": "s"},
                actor=system_principal(),
            )
            await self.contract_record_created(
                engine, ContractDoc(doc.title, doc.owner, doc.secret, doc.id)
            )
            docs[name] = doc
        return docs

    async def test_owners_get_their_records_only(
        self, contract_manager: Any, contract_engine: Any
    ) -> None:
        from resource_engine.errors import EntityNotFound

        docs = await self._seed(contract_manager, contract_engine)
        people = contract_principals()
        got = await contract_manager.get(CONTRACT_DOCS, docs["bob"].id, actor=people["bob"])
        assert got.title == "bob's"
        with pytest.raises(EntityNotFound):
            await contract_manager.get(CONTRACT_DOCS, docs["ann"].id, actor=people["bob"])
        authz = contract_manager.authorizer
        record = ContractDoc("bob's", people["bob"].id, "s", docs["bob"].id)
        assert (
            await authz.check(people["bob"], f"{CONTRACT_DOCS}:update", resource=record)
        ).allowed
        assert (
            await authz.check(people["ann"], f"{CONTRACT_DOCS}:update", resource=record)
        ).allowed is False

    async def test_list_is_filtered_like_single_checks(
        self, contract_manager: Any, contract_engine: Any
    ) -> None:
        await self._seed(contract_manager, contract_engine)
        people = contract_principals()
        for name in ("ann", "bob"):
            page = await contract_manager.list(CONTRACT_DOCS, actor=people[name])
            assert [d.owner for d in page.items] == [people[name].id]
            assert page.total == 1
        assert (await contract_manager.list(CONTRACT_DOCS, actor=people["eve"])).total == 0

    async def test_create_needs_the_role(self, contract_manager: Any) -> None:
        from resource_engine.errors import PermissionDenied

        people = contract_principals()
        doc = await contract_manager.create(
            CONTRACT_DOCS, {"title": "t", "owner": people["bob"].id}, actor=people["bob"]
        )
        assert doc.id is not None
        with pytest.raises(PermissionDenied):
            await contract_manager.create(
                CONTRACT_DOCS, {"title": "t", "owner": people["eve"].id}, actor=people["eve"]
            )

    async def test_restricted_field_needs_the_role(
        self, contract_manager: Any, contract_engine: Any
    ) -> None:
        docs = await self._seed(contract_manager, contract_engine)
        people = contract_principals()
        ann = await contract_manager.get(CONTRACT_DOCS, docs["ann"].id, actor=people["ann"])
        assert ann.secret == "s"  # noqa: S105 - a test value
        bob = await contract_manager.get(CONTRACT_DOCS, docs["bob"].id, actor=people["bob"])
        from resource_engine.authz.fields import hidden_fields

        assert hidden_fields(bob) == {"secret"}

    async def test_anonymous_and_system_callers(
        self, contract_manager: Any, contract_engine: Any
    ) -> None:
        from resource_engine.authz.base import system_principal
        from resource_engine.errors import AuthenticationFailed

        await self._seed(contract_manager, contract_engine)
        # nobody signed in: "sign in" (RE-E701), whatever the policies say
        with pytest.raises(AuthenticationFailed):
            await contract_manager.create(CONTRACT_DOCS, {"title": "t", "owner": "x"})
        with pytest.raises(AuthenticationFailed):
            await contract_manager.list(CONTRACT_DOCS)
        everything = await contract_manager.list(CONTRACT_DOCS, actor=system_principal())
        assert everything.total == 2


class LockContract:
    """Behaviour of a ``LockProvider``. Fixture: ``lock_provider``."""

    @pytest.fixture
    def lock_provider(self) -> Any:
        """Override: the ``LockProvider`` under test."""
        raise NotImplementedError("Provide the LockProvider under test")

    async def test_one_owner_at_a_time(self, lock_provider: Any) -> None:
        ttl = timedelta(minutes=1)
        assert await lock_provider.acquire("job", "a", ttl)
        assert not await lock_provider.acquire("job", "b", ttl)
        assert await lock_provider.acquire("job", "a", ttl)  # renew
        assert await lock_provider.acquire("other", "b", ttl)

    async def test_release_frees_only_for_the_owner(self, lock_provider: Any) -> None:
        ttl = timedelta(minutes=1)
        assert await lock_provider.acquire("job", "a", ttl)
        await lock_provider.release("job", "b")
        assert not await lock_provider.acquire("job", "b", ttl)
        await lock_provider.release("job", "a")
        assert await lock_provider.acquire("job", "b", ttl)

    async def test_expired_lease_can_be_taken(self, lock_provider: Any) -> None:
        assert await lock_provider.acquire("job", "a", timedelta(milliseconds=50))
        await asyncio.sleep(0.1)
        assert await lock_provider.acquire("job", "b", timedelta(minutes=1))

    async def test_racing_owners_one_wins(self, lock_provider: Any) -> None:
        ttl = timedelta(minutes=1)
        results = await asyncio.gather(
            *(lock_provider.acquire("race", f"w{i}", ttl) for i in range(5))
        )
        assert results.count(True) == 1


class ConcurrencyLimiterContract:
    """Behaviour of a ``ConcurrencyLimiter``. Fixture: ``concurrency_limiter``.

    Keys are unique per test (``contract_key``), so a shared store needs no
    cleaning between tests.
    """

    @pytest.fixture
    def concurrency_limiter(self) -> Any:
        """Override: the ``ConcurrencyLimiter`` under test."""
        raise NotImplementedError("Provide the ConcurrencyLimiter under test")

    @pytest.fixture
    def contract_key(self) -> str:
        """A key no other test uses."""
        import secrets

        return f"contract:{secrets.token_hex(6)}"

    async def test_holds_at_most_the_limit(
        self, concurrency_limiter: Any, contract_key: str
    ) -> None:
        first = await concurrency_limiter.acquire(contract_key, 2, 60)
        second = await concurrency_limiter.acquire(contract_key, 2, 60)
        assert first is not None and second is not None and first != second
        assert await concurrency_limiter.acquire(contract_key, 2, 60) is None
        assert await concurrency_limiter.active(contract_key) == 2
        assert await concurrency_limiter.acquire(contract_key + ":other", 2, 60) is not None

    async def test_release_frees_a_slot_once(
        self, concurrency_limiter: Any, contract_key: str
    ) -> None:
        lease = await concurrency_limiter.acquire(contract_key, 1, 60)
        assert lease is not None
        await concurrency_limiter.release(lease)
        await concurrency_limiter.release(lease)  # twice: nothing more is freed
        again = await concurrency_limiter.acquire(contract_key, 1, 60)
        assert again is not None
        assert await concurrency_limiter.acquire(contract_key, 1, 60) is None
        assert await concurrency_limiter.active(contract_key) == 1

    async def test_expired_slots_free_themselves(
        self, concurrency_limiter: Any, contract_key: str
    ) -> None:
        assert await concurrency_limiter.acquire(contract_key, 1, 0.05) is not None
        await asyncio.sleep(0.2)
        assert await concurrency_limiter.active(contract_key) == 0
        assert await concurrency_limiter.acquire(contract_key, 1, 60) is not None

    async def test_racing_callers_never_pass_the_limit(
        self, concurrency_limiter: Any, contract_key: str
    ) -> None:
        leases = await asyncio.gather(
            *(concurrency_limiter.acquire(contract_key, 3, 60) for _ in range(12))
        )
        assert sum(lease is not None for lease in leases) == 3
        assert await concurrency_limiter.active(contract_key) == 3


class IdempotencyContract:
    """Behaviour of an ``IdempotencyStore``. Fixture: ``contract_uow_factory``
    (units of work with ``idempotency()``)."""

    @pytest.fixture
    def contract_uow_factory(self) -> Callable[[], Any]:
        """Override: a factory of units of work with ``idempotency()``."""
        raise NotImplementedError("Provide a unit of work factory whose units have idempotency()")

    @staticmethod
    def record(key: str = "k", *, ttl: timedelta = timedelta(hours=1), fp: str = "f" * 64) -> Any:
        """An idempotency record for the tests."""
        from resource_engine.ports.idempotency import IdempotencyRecord

        now = datetime.now(UTC)
        return IdempotencyRecord(
            scope="user:ana", key=key, fingerprint=fp, resource="invoices", operation="create",
            result={"kind": "model", "data": {"id": 1, "amount": "1.50"}},
            created_at=now, expires_at=now + ttl,
        )  # fmt: skip

    async def _get(self, factory: Callable[[], Any], key: str = "k") -> Any:
        async with factory() as uow:
            return await uow.idempotency().get("user:ana", key)

    async def test_committed_records_come_back(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            await uow.idempotency().put(self.record())
            await uow.commit()
        found = await self._get(contract_uow_factory)
        assert found.fingerprint == "f" * 64 and found.operation == "create"
        assert found.result == {"kind": "model", "data": {"id": 1, "amount": "1.50"}}
        assert await self._get(contract_uow_factory, "other") is None

    async def test_rolled_back_records_are_discarded(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            await uow.idempotency().put(self.record())
        assert await self._get(contract_uow_factory) is None

    async def test_a_second_commit_of_the_same_key_fails(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as first, contract_uow_factory() as second:
            await first.idempotency().put(self.record())
            await first.commit()
            with pytest.raises(Exception):  # noqa: B017, PT011 - a primary key violation, per store
                await second.idempotency().put(self.record(fp="e" * 64))
                await second.commit()
        assert (await self._get(contract_uow_factory)).fingerprint == "f" * 64

    async def test_an_expired_record_is_replaced(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            await uow.idempotency().put(self.record(ttl=timedelta(seconds=-1)))
            await uow.commit()
        async with contract_uow_factory() as uow:
            await uow.idempotency().put(self.record(fp="e" * 64))
            await uow.commit()
        assert (await self._get(contract_uow_factory)).fingerprint == "e" * 64

    async def test_purge_deletes_expired_records(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        async with contract_uow_factory() as uow:
            for n in range(3):
                await uow.idempotency().put(self.record(f"old{n}", ttl=timedelta(seconds=-1)))
            await uow.idempotency().put(self.record("fresh"))
            await uow.commit()
        async with contract_uow_factory() as uow:
            assert await uow.idempotency().purge(datetime.now(UTC), 2) == 2
            assert await uow.idempotency().purge(datetime.now(UTC), 10) == 1
            await uow.commit()
        assert await self._get(contract_uow_factory, "fresh") is not None


class ActivityLogContract:
    """Behaviour of an ``ActivityLog``. Fixture: ``activity_log``."""

    @pytest.fixture
    def activity_log(self) -> Any:
        """Override: the ``ActivityLog`` under test."""
        raise NotImplementedError("Provide an ActivityLog")

    async def test_deliveries_by_message_oldest_first(self, activity_log: Any) -> None:
        from resource_engine.ports.activity import DeliveryRecord

        now = datetime.now(UTC)
        later = DeliveryRecord("mailer", "m1", "InvoiceApproved", "retry", 0.25,
                               error="RE-E501: down", at=now)  # fmt: skip
        first = DeliveryRecord("billing", "m1", "InvoiceApproved", "ack", 0.01,
                               at=now - timedelta(seconds=1))  # fmt: skip
        other = DeliveryRecord("billing", "m2", "InvoiceApproved", "ack", 0.01, at=now)
        for record in (later, first, other):
            await activity_log.record_delivery(record)
        found = await activity_log.deliveries("m1")
        assert [(d.consumer, d.outcome, d.error) for d in found] == [
            ("billing", "ack", None),
            ("mailer", "retry", "RE-E501: down"),
        ]
        assert found[1].at == now and found[1].seconds == 0.25
        assert await activity_log.deliveries("missing") == []

    async def test_purge_deletes_old_records_in_batches(self, activity_log: Any) -> None:
        from resource_engine.ports.activity import DeliveryRecord

        now = datetime.now(UTC)
        for i in range(3):
            await activity_log.record_delivery(
                DeliveryRecord("c", f"old{i}", "T", "ack", 0.0, at=now - timedelta(days=10))
            )
        await activity_log.record_delivery(DeliveryRecord("c", "new", "T", "ack", 0.0, at=now))
        before = now - timedelta(days=1)
        assert await activity_log.purge(before, 2) == 2
        assert await activity_log.purge(before, 10) == 1
        assert len(await activity_log.deliveries("new")) == 1

    async def test_workers_register_their_jobs(self, activity_log: Any) -> None:
        from resource_engine.ports.activity import JobInfo

        await activity_log.register_jobs("w1", [JobInfo("outbox", 1.0), JobInfo("timers", 60.0)])
        await activity_log.register_jobs("w2", [JobInfo("timers", 60.0, single=True, ttl=120.0)])
        await activity_log.register_jobs("w1", [JobInfo("outbox", 2.0)])  # replaces w1's
        workers = {w.owner: w for w in await activity_log.workers()}
        assert set(workers) == {"w1", "w2"}
        assert workers["w1"].jobs == (JobInfo("outbox", 2.0),)
        assert workers["w2"].jobs[0].single and workers["w2"].jobs[0].ttl == 120.0

    async def test_scheduled_jobs_keep_their_schedule(self, activity_log: Any) -> None:
        from datetime import UTC, datetime

        from resource_engine.ports.activity import JobInfo

        info = JobInfo(
            "closing",
            0.0,
            single=True,
            schedule="at 19:00 (Europe/Madrid)",
            next_run=datetime(2026, 12, 7, 18, 0, tzinfo=UTC),
        )
        await activity_log.register_jobs("w1", [info])
        [worker] = await activity_log.workers()
        assert worker.jobs == (info,)

    async def test_job_runs_newest_first(self, activity_log: Any) -> None:
        from resource_engine.ports.activity import JobRunRecord

        now = datetime.now(UTC)
        await activity_log.record_job_run(
            JobRunRecord("outbox", "ok", 0.1, "w1", at=now - timedelta(minutes=2))
        )
        await activity_log.record_job_run(
            JobRunRecord("outbox", "failed", 0.2, "w1", error="RE-E501: down", at=now)
        )
        await activity_log.record_job_run(JobRunRecord("timers", "skipped", 0.0, "w2", at=now))
        runs = await activity_log.job_runs("outbox")
        assert [(r.outcome, r.error) for r in runs] == [("failed", "RE-E501: down"), ("ok", None)]
        assert len(await activity_log.job_runs()) == 3
        assert len(await activity_log.job_runs(limit=1)) == 1

    async def test_run_requests_are_claimed_once(self, activity_log: Any) -> None:
        request = await activity_log.request_run("timers", "oidc:ana")
        other = await activity_log.request_run("reports", "oidc:ana")
        assert (await activity_log.run_request(request.id)).status == "pending"
        assert await activity_log.claim_requests("w1", ["outbox"]) == []  # not its job
        [claimed] = await activity_log.claim_requests("w1", ["timers"])
        assert claimed.id == request.id and claimed.status == "running"
        assert claimed.claimed_by == "w1" and claimed.requested_by == "oidc:ana"
        assert await activity_log.claim_requests("w2", ["timers"]) == []  # already claimed
        await activity_log.finish_request(request.id, "failed", "RuntimeError: boom")
        done = await activity_log.run_request(request.id)
        assert done.status == "failed" and done.error == "RuntimeError: boom" and done.finished_at
        assert (await activity_log.run_request(other.id)).status == "pending"
        assert await activity_log.run_request("missing") is None

    async def test_purge_covers_runs_requests_and_workers(self, activity_log: Any) -> None:
        from resource_engine.ports.activity import JobInfo, JobRunRecord

        old = datetime.now(UTC) - timedelta(days=10)
        await activity_log.record_job_run(JobRunRecord("outbox", "ok", 0.1, "w1", at=old))
        await activity_log.register_jobs("w1", [JobInfo("outbox", 1.0)])
        request = await activity_log.request_run("outbox", None)
        await activity_log.finish_request(request.id, "ok")
        pending = await activity_log.request_run("outbox", None)
        assert await activity_log.purge(datetime.now(UTC) + timedelta(seconds=1), 100) >= 3
        assert await activity_log.job_runs() == []
        assert await activity_log.run_request(request.id) is None
        assert await activity_log.run_request(pending.id) is not None  # never purged unfinished
        assert await activity_log.workers() == []

    async def test_dead_letters_newest_first(self, activity_log: Any) -> None:
        from resource_engine.ports.activity import DeliveryRecord

        now = datetime.now(UTC)
        await activity_log.record_delivery(
            DeliveryRecord("billing", "m1", "T", "dead_letter", 0.1, error="RE-E406: no", at=now)
        )
        await activity_log.record_delivery(DeliveryRecord("billing", "m2", "T", "ack", 0.1, at=now))
        await activity_log.record_delivery(
            DeliveryRecord("mailer", "m3", "T", "dead_letter", 0.1, at=now - timedelta(minutes=1))
        )
        found = await activity_log.dead_letters()
        assert [(d.message_id, d.error) for d in found] == [("m1", "RE-E406: no"), ("m3", None)]
        assert len(await activity_log.dead_letters(limit=1)) == 1


class SearchEngineContract:
    """Behaviour of a ``SearchEngine`` (docs/search.md), on a resource
    ``articles`` with text fields ``title`` and ``body`` and the tenant in
    ``org``; ids are integers.

    Fixtures:
        search_engine: the engine under test, with no articles.
        add: ``async (id, title, body, org)`` makes an article searchable: the
            engine's ``index`` by default; engines that read the application's
            tables override it to insert the row.
        delete: ``async (id)`` deletes one: ``remove`` by default, or the row.
    """

    @pytest.fixture
    def search_engine(self) -> Any:
        """Override: the engine under test."""
        raise NotImplementedError

    @pytest.fixture
    def add(self, search_engine: Any) -> Any:
        """Override for engines that read the application's tables."""

        async def add(entity_id: int, title: str, body: str, org: str = "acme") -> None:
            document = {"title": title, "body": body}
            await search_engine.index("articles", entity_id, document, org)

        return add

    @pytest.fixture
    def delete(self, search_engine: Any) -> Any:
        """Override for engines that read the application's tables."""

        async def delete(entity_id: int) -> None:
            await search_engine.remove("articles", entity_id)

        return delete

    @staticmethod
    def request(text: str, **kw: Any) -> Any:
        """A search of the articles of ``acme``, in both fields."""
        from resource_engine.ports.search import SearchRequest

        options: dict[str, Any] = {
            "fields": ("title", "body"),
            "limit": 50,
            "tenant": "acme",
            "tenant_field": "org",
            **kw,
        }
        return SearchRequest("articles", text, **options)

    async def test_every_word_in_some_field(self, search_engine: Any, add: Any) -> None:
        await add(1, "Invoice for Sants", "paid by transfer")
        await add(2, "Invoice for Gracia", "paid in cash")
        await add(3, "Receipt", "nothing to see")
        assert set(await search_engine.search(self.request("invoice"))) == {1, 2}
        assert list(await search_engine.search(self.request("invoice transfer"))) == [1]
        assert list(await search_engine.search(self.request("INVOICE Gracia"))) == [2]
        assert list(await search_engine.search(self.request("invoice receipt"))) == []

    async def test_whole_words(self, search_engine: Any, add: Any) -> None:
        await add(1, "Anna", "")
        assert list(await search_engine.search(self.request("ana"))) == []

    async def test_only_the_fields_asked(self, search_engine: Any, add: Any) -> None:
        await add(1, "Public title", "secret body")
        assert list(await search_engine.search(self.request("secret", fields=("title",)))) == []
        assert list(await search_engine.search(self.request("secret"))) == [1]

    async def test_best_match_first(self, search_engine: Any, add: Any) -> None:
        await add(1, "tax", "a note")
        await add(2, "tax tax", "tax return and tax rates")
        assert list(await search_engine.search(self.request("tax"))) == [2, 1]

    async def test_the_tenant(self, search_engine: Any, add: Any) -> None:
        await add(1, "shared word", "", org="acme")
        await add(2, "shared word", "", org="globex")
        assert list(await search_engine.search(self.request("shared"))) == [1]
        everyone = self.request("shared", tenant=None, tenant_field=None)
        assert set(await search_engine.search(everyone)) == {1, 2}

    async def test_the_limit(self, search_engine: Any, add: Any) -> None:
        for n in range(1, 6):
            await add(n, "many", "")
        assert len(await search_engine.search(self.request("many", limit=3))) == 3

    async def test_a_deleted_record(self, search_engine: Any, add: Any, delete: Any) -> None:
        await add(1, "gone soon", "")
        await delete(1)
        assert list(await search_engine.search(self.request("gone"))) == []

    async def test_a_replaced_record(self, search_engine: Any, add: Any) -> None:
        await add(1, "old words", "")
        await add(1, "new words", "")
        assert list(await search_engine.search(self.request("old"))) == []
        assert list(await search_engine.search(self.request("new"))) == [1]

    async def test_nothing_to_search(self, search_engine: Any, add: Any) -> None:
        await add(1, "something", "")
        assert list(await search_engine.search(self.request("something", fields=()))) == []


__all__ = [
    "CONTRACT_DOCS",
    "CONTRACT_RESOURCE",
    "CONTRACT_ROWS",
    "CONTRACT_VERSIONED",
    "ActivityLogContract",
    "AuthorizerContract",
    "BlobStoreContract",
    "ConcurrencyLimiterContract",
    "ConditionContract",
    "ContractDoc",
    "ContractItem",
    "ContractVersioned",
    "IdempotencyContract",
    "InboxContract",
    "LockContract",
    "MessagePublisherContract",
    "MessageSourceContract",
    "OutboxContract",
    "ReadOnlyRepositoryContract",
    "Receive",
    "RepositoryContract",
    "SearchEngineContract",
    "Send",
    "UnitOfWorkContract",
    "VersionContract",
    "contract_envelope",
    "contract_principals",
    "contract_registry",
    "drain",
    "missing_capabilities",
    "require_capability",
]


# --------------------------------------------------------- related records

CONTRACT_PROJECTS = "contract_projects"
CONTRACT_MEMBERS = "contract_members"
CONTRACT_GROUP_MEMBERS = "contract_group_members"
CONTRACT_TASKS = "contract_tasks"


@dataclass
class ContractProject:
    """Protected record of ``RelatedContract``: members see it."""

    name: str
    team: str | None = None
    status: str = "open"
    id: int | None = None


@dataclass
class ContractMember:
    """A membership of ``RelatedContract``: of a user or of a group, in a tenant."""

    project_id: int | None
    user_id: str | None = None
    group: str | None = None
    team: str | None = None
    role: str = "member"
    tenant: str | None = "a"
    id: int | None = None


@dataclass
class ContractGroupMember:
    """Who belongs to a group (``RelatedContract``'s nested ``related``)."""

    group: str
    user_id: str
    id: int | None = None


@dataclass
class ContractTask:
    """A task of a project: everyone sees tasks, ``expand`` shows visible projects only."""

    title: str
    project_id: int | None = None
    id: int | None = None


def related_contract_registry() -> Any:
    """The resources of ``RelatedContract``: map ``ContractProject``,
    ``ContractMember``, ``ContractGroupMember`` and ``ContractTask`` (with their
    fields as columns) in your adapter's tests."""
    from pydantic import BaseModel, ConfigDict
    from statemachine import State, StateMachine

    from resource_engine.application.registry import ResourceRegistry
    from resource_engine.application.relations import Reference
    from resource_engine.application.resource import Resource
    from resource_engine.application.state_machines import Machine

    class Flow(StateMachine):
        open = State(initial=True)
        closed = State(final=True)
        close = open.to(closed)

    class ProjectIn(BaseModel):
        name: str
        team: str | None = None

    class ProjectOut(ProjectIn):
        model_config = ConfigDict(from_attributes=True)
        id: int
        status: str

    class MemberIn(BaseModel):
        project_id: int | None = None
        user_id: str | None = None
        group: str | None = None
        team: str | None = None
        role: str = "member"

    class MemberOut(MemberIn):
        model_config = ConfigDict(from_attributes=True)
        id: int
        tenant: str | None = None

    class GroupMemberIn(BaseModel):
        group: str
        user_id: str

    class GroupMemberOut(GroupMemberIn):
        model_config = ConfigDict(from_attributes=True)
        id: int

    class TaskIn(BaseModel):
        title: str
        project_id: int | None = None

    class TaskOut(TaskIn):
        model_config = ConfigDict(from_attributes=True)
        id: int

    class Projects(Resource):
        name = CONTRACT_PROJECTS
        model = ContractProject
        schemas = {"create": ProjectIn, "update": ProjectIn, "read": ProjectOut}
        operations = ["list", "get", "create", "update", "delete"]
        machines = {"flow": Machine(Flow, field="status")}
        listing = Listing(filterable=["team"], sortable=["name"])

    class Members(Resource):
        name = CONTRACT_MEMBERS
        model = ContractMember
        schemas = {"create": MemberIn, "update": MemberIn, "read": MemberOut}
        operations = ["list", "get", "create"]
        access = Access(tenant_field="tenant")

    class GroupMembers(Resource):
        name = CONTRACT_GROUP_MEMBERS
        model = ContractGroupMember
        schemas = {"create": GroupMemberIn, "read": GroupMemberOut}
        operations = ["list", "get", "create"]

    class Tasks(Resource):
        name = CONTRACT_TASKS
        model = ContractTask
        schemas = {"create": TaskIn, "read": TaskOut}
        operations = ["list", "get", "create"]
        references = {"project_id": Reference(CONTRACT_PROJECTS)}
        listing = Listing(sortable=["title"])

    registry = ResourceRegistry()
    for resource in (Projects, Members, GroupMembers, Tasks):
        registry.register(resource)
    return registry


def _member_of(where: Any = None, on: dict[str, str] | None = None) -> dict[str, Any]:
    """``related`` on ``CONTRACT_MEMBERS`` for the caller (``user_id``)."""
    mine: Any = {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]}
    return {
        "related": {
            "resource": CONTRACT_MEMBERS,
            "on": on or {"project_id": "resource.id"},
            "where": mine if where is None else {"and": [mine, where]},
        }
    }


#: Members see a project; through a group they belong to, too (nested ``related``).
CONTRACT_SEE = {
    "or": [
        _member_of(),
        {
            "related": {
                "resource": CONTRACT_MEMBERS,
                "on": {"project_id": "resource.id"},
                "where": {
                    "related": {
                        "resource": CONTRACT_GROUP_MEMBERS,
                        "on": {"group": "related.group"},
                        "where": {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]},
                    }
                },
            }
        },
    ]
}


class RelatedContract:
    """``related`` conditions (``supports_related = True``): access through the
    rows of another resource, a memberships table, applied by the store to
    lists, reads, writes, transitions, ``expand`` and exports.

    Serve the resources of ``related_contract_registry()``. Stores that can't
    read related records declare ``supports_related = False``: the cases are
    then skipped and the store must refuse with ``ConditionNotSupported``
    (RE-E705), which ``test_stores_without_it_refuse`` checks.

    The people: ``ana`` owns ``apollo``, ``ben`` is a member of ``apollo`` and
    owns ``gemini``, ``gus`` belongs to the group ``crew``, a member of
    ``mercury``; ``eve`` has a membership of ``mercury`` in another tenant.
    """

    @pytest.fixture
    def contract_uow_factory(self) -> Callable[[], Any]:
        """Override: a factory of units of work serving ``related_contract_registry()``."""
        raise NotImplementedError("Provide a unit of work factory serving the related contract")

    async def _manager(self, factory: Callable[[], Any], *policies: dict[str, Any]) -> Any:
        from resource_engine.application.manager import ResourceManager
        from resource_engine.authz import AuthzConfig, IdpRoleSource, Policy, PolicyAuthorizer
        from resource_engine.testing.memory import InMemoryStore

        # policies are data: kept apart, in memory, so any store can serve the records
        registry = related_contract_registry()
        registry.register_authz()
        store = InMemoryStore.from_registry(registry)
        async with store.unit_of_work() as uow:
            for i, policy in enumerate(policies):
                await uow.repository("authz_policies").add(
                    Policy(
                        id=f"p{i}",
                        name=policy["name"],
                        effect=policy.get("effect", "allow"),
                        actions=policy["actions"],
                        subjects={"roles": ["staff"]},
                        condition=policy.get("condition"),
                    )
                )
            await uow.commit()
        config = AuthzConfig(role_source=IdpRoleSource({"staff": "staff"}))
        return ResourceManager(
            related_contract_registry(),
            factory,
            authorizer=PolicyAuthorizer(config, store.unit_of_work),
        )

    @staticmethod
    def people() -> dict[str, Any]:
        """``ana``, ``ben``, ``gus``, ``eve`` (staff, tenant ``a``) and ``zed`` (no role)."""
        from resource_engine.ports.identity import Principal

        roles = {"ana": {"staff"}, "ben": {"staff"}, "gus": {"staff"}, "eve": {"staff"}}
        return {
            name: Principal(
                subject=name, issuer="idp", roles=frozenset(roles.get(name, ())), tenant="a"
            )
            for name in ("ana", "ben", "gus", "eve", "zed")
        }

    async def _seed(self, factory: Callable[[], Any]) -> dict[str, Any]:
        people = self.people()
        async with factory() as uow:
            require_related(uow)
            projects = uow.repository(CONTRACT_PROJECTS)
            ids = {}
            for name, team in (("apollo", "x"), ("gemini", None), ("mercury", "y"), ("vega", None)):
                ids[name] = (await projects.add(ContractProject(name, team))).id
            members = uow.repository(CONTRACT_MEMBERS)
            rows = [
                ContractMember(ids["apollo"], people["ana"].id, role="owner", team="x"),
                ContractMember(ids["apollo"], people["ben"].id, team="z"),
                ContractMember(ids["gemini"], people["ben"].id, role="owner"),
                ContractMember(ids["mercury"], None, group="crew"),
                ContractMember(ids["mercury"], people["eve"].id, tenant="b"),
                ContractMember(None, people["zed"].id),  # a NULL never matches
            ]
            for row in rows:
                await members.add(row)
            await uow.repository(CONTRACT_GROUP_MEMBERS).add(
                ContractGroupMember("crew", people["gus"].id)
            )
            tasks = uow.repository(CONTRACT_TASKS)
            for project in ("apollo", "mercury"):
                await tasks.add(ContractTask(f"{project} task", ids[project]))
            await uow.commit()
        return ids

    SEE = {
        "name": "see",
        "actions": [f"{CONTRACT_PROJECTS}:list", f"{CONTRACT_PROJECTS}:get"],
        "condition": CONTRACT_SEE,
    }
    OWN = {
        "name": "owners change",
        "actions": [
            f"{CONTRACT_PROJECTS}:update",
            f"{CONTRACT_PROJECTS}:delete",
            f"{CONTRACT_PROJECTS}:transition:close",
        ],
        "condition": _member_of({"eq": [{"attr": "related.role"}, "owner"]}),
    }
    TASKS = {"name": "tasks", "actions": [f"{CONTRACT_TASKS}:list", f"{CONTRACT_TASKS}:get"]}
    #: the memberships' own policy: nobody may read them, and it must not matter
    HIDDEN = {
        "name": "memberships are private",
        "effect": "deny",
        "actions": [f"{CONTRACT_MEMBERS}:list", f"{CONTRACT_MEMBERS}:get"],
    }

    async def _names(self, manager: Any, who: str, **query: Any) -> list[str]:
        page = await manager.list(
            CONTRACT_PROJECTS,
            ListQuery(order_by=["name"], **query),
            actor=self.people()[who],
        )
        return [p.name for p in page.items]

    async def test_supports_related(self, contract_uow_factory: Callable[[], Any]) -> None:
        async with contract_uow_factory() as uow:
            require_related(uow)
            assert getattr(uow.repository(CONTRACT_PROJECTS), "supports_conditions", False)

    async def test_members_list_and_get_their_projects(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        from resource_engine.errors import EntityNotFound

        ids = await self._seed(contract_uow_factory)
        manager = await self._manager(contract_uow_factory, self.SEE, self.HIDDEN)
        people = self.people()
        assert await self._names(manager, "ana") == ["apollo"]
        assert await self._names(manager, "ben") == ["apollo", "gemini"]
        assert await self._names(manager, "gus") == ["mercury"]  # through the group
        got = await manager.get(CONTRACT_PROJECTS, ids["gemini"], actor=people["ben"])
        assert got.name == "gemini"
        for who, project in (("ana", "gemini"), ("ben", "vega"), ("gus", "apollo")):
            with pytest.raises(EntityNotFound):  # 404, not 403, as for owner_field
                await manager.get(CONTRACT_PROJECTS, ids[project], actor=people[who])

    async def test_a_related_row_of_another_tenant_never_matches(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        from resource_engine.errors import EntityNotFound

        ids = await self._seed(contract_uow_factory)
        manager = await self._manager(contract_uow_factory, self.SEE)
        assert await self._names(manager, "eve") == []
        with pytest.raises(EntityNotFound):
            await manager.get(CONTRACT_PROJECTS, ids["mercury"], actor=self.people()["eve"])

    async def test_null_on_columns_never_match(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        ids = await self._seed(contract_uow_factory)
        teams = {
            "name": "same team",
            "actions": [f"{CONTRACT_PROJECTS}:list", f"{CONTRACT_PROJECTS}:get"],
            # several on pairs: the membership's team must be the project's
            "condition": _member_of(on={"project_id": "resource.id", "team": "resource.team"}),
        }
        manager = await self._manager(contract_uow_factory, teams)
        # ana's membership has team x like apollo; ben's (z) differs; gemini's team is NULL
        assert await self._names(manager, "ana") == ["apollo"]
        assert await self._names(manager, "ben") == []
        assert ids["gemini"] is not None

    async def test_not_related(self, contract_uow_factory: Callable[[], Any]) -> None:
        from resource_engine.errors import EntityNotFound

        ids = await self._seed(contract_uow_factory)
        others = {
            "name": "projects they are not in",
            "actions": [f"{CONTRACT_PROJECTS}:list", f"{CONTRACT_PROJECTS}:get"],
            "condition": {"not": _member_of()},
        }
        manager = await self._manager(contract_uow_factory, others)
        assert await self._names(manager, "ana") == ["gemini", "mercury", "vega"]
        with pytest.raises(EntityNotFound):
            await manager.get(CONTRACT_PROJECTS, ids["apollo"], actor=self.people()["ana"])

    async def test_paging_and_counts(self, contract_uow_factory: Callable[[], Any]) -> None:
        await self._seed(contract_uow_factory)
        manager = await self._manager(contract_uow_factory, self.SEE)
        ben = self.people()["ben"]
        first = await manager.list(
            CONTRACT_PROJECTS, ListQuery(order_by=["name"], limit=1), actor=ben
        )
        second = await manager.list(
            CONTRACT_PROJECTS, ListQuery(order_by=["name"], limit=1, offset=1), actor=ben
        )
        assert (first.total, second.total) == (2, 2)
        assert [p.name for p in (*first.items, *second.items)] == ["apollo", "gemini"]
        filtered = await self._names(manager, "ben", filters={"team": "x"})
        assert filtered == ["apollo"]

    async def test_writes_and_transitions_need_the_owner_row(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        from resource_engine.errors import EntityNotFound, PermissionDenied

        ids = await self._seed(contract_uow_factory)
        manager = await self._manager(contract_uow_factory, self.SEE, self.OWN, self.HIDDEN)
        people = self.people()
        renamed = await manager.update(
            CONTRACT_PROJECTS, ids["apollo"], {"name": "apollo 11"}, actor=people["ana"]
        )
        assert renamed.name == "apollo 11"
        with pytest.raises(PermissionDenied):  # a member sees it: 403
            await manager.update(
                CONTRACT_PROJECTS, ids["apollo"], {"name": "x"}, actor=people["ben"]
            )
        with pytest.raises(PermissionDenied):
            await manager.transition(CONTRACT_PROJECTS, ids["apollo"], "close", actor=people["ben"])
        with pytest.raises(EntityNotFound):  # not a member: 404
            await manager.delete(CONTRACT_PROJECTS, ids["gemini"], actor=people["ana"])
        closed = await manager.transition(
            CONTRACT_PROJECTS, ids["gemini"], "close", actor=people["ben"]
        )
        assert closed.status == "closed"
        await manager.delete(CONTRACT_PROJECTS, ids["gemini"], actor=people["ben"])
        assert await self._names(manager, "ben") == ["apollo 11"]

    async def test_expand_leaves_out_projects_the_caller_cannot_see(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        await self._seed(contract_uow_factory)
        manager = await self._manager(contract_uow_factory, self.SEE, self.TASKS)
        page = await manager.list(
            CONTRACT_TASKS,
            ListQuery(order_by=["title"]),
            actor=self.people()["ana"],
            expand=["project"],
        )
        from resource_engine.application.relations import expansions

        projects = {t.title: expansions(t).get("project") for t in page.items}
        apollo = projects["apollo task"]
        assert apollo is not None and apollo.name == "apollo"
        assert projects["mercury task"] is None

    async def test_exports_hold_the_visible_records_only(
        self, contract_uow_factory: Callable[[], Any]
    ) -> None:
        from resource_engine.exports import export_table

        await self._seed(contract_uow_factory)
        manager = await self._manager(contract_uow_factory, self.SEE)
        content, _, _ = await export_table(
            manager, CONTRACT_PROJECTS, actor=self.people()["ben"], columns=["name"]
        )
        assert sorted(content.decode("utf-8-sig").split()[1:]) == ["apollo", "gemini"]

    async def test_stores_without_it_refuse(self, contract_uow_factory: Callable[[], Any]) -> None:
        from resource_engine.errors import ConditionNotSupported

        async with contract_uow_factory() as uow:
            if getattr(uow.repository(CONTRACT_PROJECTS), "supports_related", False):
                pytest.skip("the store reads related records")
        manager = await self._manager(contract_uow_factory, self.SEE)
        with pytest.raises(ConditionNotSupported):
            await manager.list(CONTRACT_PROJECTS, actor=self.people()["ana"])


def require_related(uow: Any) -> None:
    """Skip the running test when the store declares it can't read related
    records (``supports_related = False``)."""
    for name in (CONTRACT_PROJECTS, CONTRACT_MEMBERS):
        if not getattr(uow.repository(name), "supports_related", False):
            pytest.skip(f"the adapter declares supports_related=False for {name}")
