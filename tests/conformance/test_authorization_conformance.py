"""Authorization conformance: every interface decides like the core.

The same calls run as the same callers through the core (the
``ResourceManager``), REST, GraphQL and MCP; each interface must give the
core's answer: the same error code, or the same records with the same
fields. On top of that agreement, the suite pins what the answers must be:

- hidden fields (``budget``) never reach a caller without the grant, through
  a record, an ``expand``, a reverse relation or a nested GraphQL selection;
- filtering or sorting by a hidden field is refused (RE-E707), also through a
  related filter (``project.budget``);
- tenancy holds for records, references, expansions and reverse relations;
- a policy engine that fails denies (fails closed), on every interface;
- a disabled policy stops granting at once, through every interface;
- actions and transitions go through the same permission checks as CRUD;
- the explorer's engine endpoints refuse callers without the engine action.

See docs/permissions.md#conformance.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import world
from fastapi import FastAPI
from interfaces import INTERFACES, Answer, Call, Core, Rest, _actor
from resource_engine.authz import EngineAuthorizer
from resource_engine.errors import RemoteCallFailed
from resource_engine.explorer import register_explorer
from resource_engine.testing import InMemoryActivityLog
from resource_engine_fastapi import mount_resources
from resource_engine_fastapi.explorer import mount_explorer
from world import ADMIN, CALLERS, SECRET_BUDGETS, fresh

DRAFT, ACTIVE, FOREIGN = 1, 2, 3  # project ids in every fresh world
DRAFT_TASK, ACTIVE_TASK, FOREIGN_TASK = 1, 2, 3

CALLS: list[Call] = [
    # reads
    Call("list", "projects"),
    Call("list", "tasks"),
    *(Call("get", "projects", id=i) for i in (DRAFT, ACTIVE, FOREIGN)),
    *(Call("get", "tasks", id=i) for i in (DRAFT_TASK, ACTIVE_TASK, FOREIGN_TASK)),
    Call("list", "projects", filters={"status": "active"}),
    Call("list", "projects", filters={"name": "Plans"}),
    Call("list", "projects", order_by=("-name",)),
    # search and filter operators
    Call("list", "projects", search="LAUN"),
    Call("list", "projects", search="pl ans"),
    Call("list", "projects", search="%"),
    Call("list", "tasks", search="task"),
    Call("list", "projects", filters={"status[ne]": "draft"}),
    Call("list", "projects", filters={"status[in]": ["draft", "active"]}),
    Call("list", "projects", filters={"status[nin]": ["closed"]}),
    # hidden field: filters, sorting, related filters
    Call("list", "projects", filters={"budget": SECRET_BUDGETS[1]}),
    Call("list", "projects", order_by=("-budget",)),
    Call("list", "projects", filters={"budget[gte]": SECRET_BUDGETS[1]}),
    Call("list", "tasks", filters={"project.budget": SECRET_BUDGETS[1]}),
    Call("list", "tasks", filters={"project.status": "draft"}),
    # relations
    Call("list", "tasks", expand=("project",)),
    *(Call("get", "tasks", id=i, expand=("project",)) for i in (DRAFT_TASK, ACTIVE_TASK)),
    *(Call("get", "projects", id=i, expand=("tasks",)) for i in (DRAFT, ACTIVE)),
    *(Call("related", "projects", id=i, name="tasks") for i in (DRAFT, ACTIVE, FOREIGN)),
    # writes
    Call("create", "projects", data={"name": "New", "budget": 7}),
    Call("create", "projects", data={"name": "New"}),
    *(
        Call("create", "tasks", data={"title": "T", "project_id": i})
        for i in (DRAFT, ACTIVE, FOREIGN)
    ),
    *(Call("update", "projects", id=i, data={"name": "Renamed"}) for i in (DRAFT, ACTIVE, FOREIGN)),
    Call("update", "projects", id=ACTIVE, data={"budget": 1}),
    *(Call("update", "tasks", id=i, data={"title": "Renamed"}) for i in (DRAFT_TASK, FOREIGN_TASK)),
    Call("delete", "tasks", id=ACTIVE_TASK),
    Call("delete", "projects", id=ACTIVE),
    # transitions and actions
    Call("transition", "projects", id=DRAFT, name="activate"),
    Call("transition", "projects", id=ACTIVE, name="close"),  # denied: budget over 1000
    Call("transition", "projects", id=FOREIGN, name="close"),
    Call("transition", "projects", id=DRAFT, name="close"),  # not from draft
    *(
        Call("action", "projects", id=i, name="add_suffix", data={"suffix": "!"})
        for i in (DRAFT, FOREIGN)
    ),
]


def _ids(calls: list[Call]) -> list[str]:
    return [str(c) for c in calls]


async def _answer(interface: Any, call: Call, actor: Any) -> Answer:
    return await interface(await fresh()).run(call, actor)


# ------------------------------------------------------------- agreement


@pytest.mark.parametrize("caller", list(CALLERS))
@pytest.mark.parametrize("call", CALLS, ids=_ids(CALLS))
async def test_every_interface_answers_like_the_core(caller, call):
    actor = CALLERS[caller]
    expected = await _answer(Core, call, actor)
    for interface in INTERFACES:
        got = await _answer(interface, call, actor)
        assert got == expected, f"{interface.name} as {caller}: {call}"


# ---------------------------------------------------------- what is right


def _numbers(value: Any) -> set[Any]:
    if isinstance(value, dict):
        return set().union(*(_numbers(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(_numbers(v) for v in value)) if value else set()
    return {value}


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


#: The budgets each caller may see: their own organization's, with the grant.
MAY_SEE = {
    "manager": {SECRET_BUDGETS[0], SECRET_BUDGETS[1]},
    "outsider": {SECRET_BUDGETS[2]},
}


@pytest.mark.parametrize("caller", list(CALLERS))
async def test_hidden_values_never_reach_a_caller(caller):
    actor = CALLERS[caller]
    allowed = MAY_SEE.get(caller, set())
    reads = [c for c in CALLS if c.op in ("list", "get", "related")]
    for interface in (Core, *INTERFACES):
        for call in reads:
            answer = await _answer(interface, call, actor)
            leaked = (_numbers(answer.data) & set(SECRET_BUDGETS)) - allowed
            assert not leaked, f"{interface.name} as {caller}: {call} shows {leaked}"
            if caller == "member":
                assert "budget" not in _keys(answer.data), f"{interface.name}: {call}"


@pytest.mark.parametrize(
    "call",
    [
        Call("list", "projects", filters={"budget": SECRET_BUDGETS[1]}),
        Call("list", "projects", order_by=("budget",)),
        Call("list", "projects", filters={"budget[gte]": SECRET_BUDGETS[1]}),
        Call("list", "projects", filters={"budget[in]": list(SECRET_BUDGETS)}),
        Call("list", "tasks", filters={"project.budget": SECRET_BUDGETS[1]}),
    ],
    ids=str,
)
async def test_hidden_fields_cannot_be_probed(call):
    for interface in (Core, *INTERFACES):
        assert (await _answer(interface, call, world.MEMBER)).code == "RE-E707", interface.name
        assert (await _answer(interface, call, world.MANAGER)).code == "ok", interface.name


async def test_what_the_core_answers():
    """The reference itself: tenancy, hidden rows, references, deny policies."""
    expected = [
        # another organization's records don't exist for the caller
        ("outsider", Call("get", "projects", id=DRAFT), "RE-E102"),
        ("manager", Call("get", "projects", id=FOREIGN), "RE-E102"),
        ("manager", Call("update", "projects", id=FOREIGN, data={"name": "x"}), "RE-E102"),
        ("outsider", Call("related", "projects", id=DRAFT, name="tasks"), "RE-E102"),
        # rows a policy hides don't exist either
        ("member", Call("get", "projects", id=DRAFT), "RE-E102"),
        ("member", Call("related", "projects", id=DRAFT, name="tasks"), "RE-E102"),
        # a reference to a record the caller can't read is a bad reference
        ("manager", Call("create", "tasks", data={"title": "t", "project_id": FOREIGN}), "RE-E108"),
        ("member", Call("create", "tasks", data={"title": "t", "project_id": DRAFT}), "RE-E108"),
        # missing permissions are refused before anything is read
        ("member", Call("update", "projects", id=FOREIGN, data={"name": "x"}), "RE-E702"),
        ("stranger", Call("get", "projects", id=FOREIGN), "RE-E702"),
        ("member", Call("action", "projects", id=ACTIVE, name="add_suffix",
                        data={"suffix": "!"}), "RE-E702"),
        # a deny policy beats an allow
        ("manager", Call("transition", "projects", id=ACTIVE, name="close"), "RE-E702"),
        # no credentials
        ("anonymous", Call("list", "projects"), "RE-E701"),
        ("anonymous", Call("get", "projects", id=ACTIVE), "RE-E701"),
    ]  # fmt: skip
    for caller, call, code in expected:
        assert (await _answer(Core, call, CALLERS[caller])).code == code, f"{caller}: {call}"
    expanded = await _answer(Core, Call("get", "tasks", id=DRAFT_TASK, expand=("project",)),
                             world.MEMBER)  # fmt: skip
    assert expanded.code == "ok" and "project" not in expanded.data  # unreadable: left out
    page = await _answer(Core, Call("list", "projects"), world.OUTSIDER)
    assert [p["org"] for p in page.data["items"]] == ["globex"]


# ----------------------------------------------------------- fail closed


class _Down:
    """A policy engine that can't answer."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def evaluate(self, request: Any) -> Any:
        raise self.error


@pytest.mark.parametrize(
    "error",
    [RemoteCallFailed("down", service="opa", operation="evaluate"), RuntimeError("bug")],
    ids=["engine down", "engine bug"],
)
async def test_a_failing_policy_engine_denies_everywhere(error):
    for call in (
        Call("list", "projects"),
        Call("get", "projects", id=ACTIVE),
        Call("get", "tasks", id=ACTIVE_TASK, expand=("project",)),
        Call("update", "projects", id=ACTIVE, data={"name": "x"}),
        Call("transition", "projects", id=DRAFT, name="activate"),
    ):
        answers = {}
        for interface in (Core, *INTERFACES):
            down = EngineAuthorizer(_Down(error), world.config())
            target = interface(await fresh(authorizer=down))
            answers[interface.name] = await target.run(call, world.MEMBER)
        assert all(a.code != "ok" and a.data is None for a in answers.values()), (call, answers)
        assert len({a.code for a in answers.values()}) == 1, (call, answers)


# ------------------------------------------------------- policy changes


@pytest.mark.parametrize("interface", [Core, *INTERFACES], ids=lambda i: i.name)
async def test_a_disabled_policy_stops_granting_at_once(interface):
    w = await fresh()
    target = interface(w)
    call = Call("get", "projects", id=ACTIVE)
    assert (await target.run(call, world.MEMBER)).code == "ok"
    page = await w.manager.list("authz_policies", actor=ADMIN)
    [policy] = [p for p in page.items if p.name == "Members read active projects"]
    await w.manager.update("authz_policies", policy.id, {"enabled": False}, actor=ADMIN)
    assert (await target.run(call, world.MEMBER)).code == "RE-E702"


async def test_cached_records_are_checked_per_caller():
    """The record cache holds entities: every read still applies the caller's rules."""
    w = await fresh()
    rest = Rest(w)
    call = Call("get", "projects", id=ACTIVE)
    assert (await rest.run(call, world.MANAGER)).data["budget"] == SECRET_BUDGETS[1]  # cached
    member = await rest.run(call, world.MEMBER)
    assert member.code == "ok" and "budget" not in member.data
    assert (await rest.run(call, world.OUTSIDER)).code == "RE-E102"


# ------------------------------------------------------------- explorer


@pytest.mark.parametrize(
    ("caller", "status"),
    [("admin", 200), ("manager", 403), ("member", 403), ("stranger", 403), ("anonymous", 401)],
)
async def test_explorer_endpoints_need_their_engine_action(caller, status):
    w = await fresh()
    register_explorer(w.registry)
    app = FastAPI()
    mount_resources(app, w.registry, w.manager, actor_dependency=_actor)
    mount_explorer(app, w.manager, actor_dependency=_actor, activity=InMemoryActivityLog(),
                   jobs=True, outbox=True)  # fmt: skip
    actor = ADMIN if caller == "admin" else CALLERS[caller]
    from interfaces import _token

    token = _token(actor)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://api") as api:  # fmt: skip
        for method, path in (
            ("GET", "/_explorer/jobs"),
            ("GET", "/_explorer/outbox"),
            ("GET", "/_explorer/dead-letters"),
        ):
            response = await api.request(method, path, headers=headers)
            assert response.status_code == status, (caller, path, response.text)
        run = await api.post("/_explorer/jobs/nightly/run", headers=headers)
        # admins may run jobs: this one is unknown (404); the others may not ask
        assert run.status_code == (404 if caller == "admin" else status), run.text


# ----------------------------------------------- other stores and authorizers


@pytest.mark.parametrize("caller", list(CALLERS))
async def test_sql_storage_decides_like_memory(caller, tmp_path):
    """Row filters and field rules compiled to SQL answer what the in-memory
    store answers, for every call. The interfaces don't depend on the store,
    so this carries the agreement above over to SQL."""
    actor = CALLERS[caller]
    for n, call in enumerate(CALLS):
        expected = await _answer(Core, call, actor)
        w = await fresh(sql=str(tmp_path / f"{n}.db"))
        try:
            got = await Core(w).run(call, actor)
        finally:
            await w.close()
        assert got == expected, f"sql as {caller}: {call}"


@pytest.mark.parametrize("caller", list(CALLERS))
async def test_a_policy_engine_decides_like_the_policies(caller):
    """The same rules in an external policy engine (``EngineAuthorizer`` over
    ``ConditionEngine``, as OPA or Cedar would hold them) give the same answers
    as the built-in policies, for every call."""
    from resource_engine.testing.engine import ConditionEngine

    actor = CALLERS[caller]
    for call in CALLS:
        expected = await _answer(Core, call, actor)
        engine = EngineAuthorizer(ConditionEngine(world.engine_rules()), world.config())
        got = await Core(await fresh(authorizer=engine)).run(call, actor)
        assert got == expected, f"policy engine as {caller}: {call}"


# ------------------------------------------------------ long operations


async def _api_and_worker():
    """Two instances on the same data, each with its own authorizer (and its
    own policy cache): the API takes the request, the worker runs it later."""
    from resource_engine import ResourceManager
    from resource_engine.authz import PolicyAuthorizer
    from resource_engine.testing import InMemoryBlobStore

    w = await fresh()
    blobs = InMemoryBlobStore()
    authorizers = [PolicyAuthorizer(world.config(), w.store.unit_of_work) for _ in range(2)]
    api, worker = (
        ResourceManager(w.registry, w.store.unit_of_work, authorizer=a, blob_store=blobs)
        for a in authorizers
    )
    return w, api, worker, authorizers[1]


async def test_a_background_export_runs_as_its_requester():
    from resource_engine import ListQuery

    _, api, worker, _ = await _api_and_worker()
    job = await api.exports.request("projects", ListQuery(), format="csv", actor=world.MEMBER)
    await worker.exports.run_once()
    _meta, stream = await api.exports.open(job.id, actor=world.MEMBER)
    text = b"".join([chunk async for chunk in stream]).decode("utf-8-sig")
    _header, *rows = text.strip().splitlines()
    assert len(rows) == 1 and rows[0].startswith(f"{ACTIVE},")  # the member's rows only
    assert all(str(b) not in text for b in SECRET_BUDGETS)  # hidden fields are empty cells


async def test_a_permission_withdrawn_before_the_export_runs_is_honoured():
    """The export is checked again when the worker runs it: a policy disabled
    after the request, once the worker hears of it (``PolicyChanged``, or its
    cache's ttl), refuses it and no file is written."""
    from resource_engine import ListQuery

    _, api, worker, worker_policies = await _api_and_worker()
    await worker.list("projects", actor=world.MEMBER)  # the worker's cache is warm
    job = await api.exports.request("projects", ListQuery(), format="csv", actor=world.MEMBER)
    page = await api.list("authz_policies", actor=ADMIN)
    [policy] = [p for p in page.items if p.name == "Members read active projects"]
    await api.update("authz_policies", policy.id, {"enabled": False}, actor=ADMIN)
    worker_policies.invalidate()  # what its PolicyChanged consumer does
    await worker.exports.run_once()
    finished = await api.exports.get(job.id, actor=world.MEMBER)
    assert finished.status == "failed" and finished.error["code"] == "RE-E702"
    with pytest.raises(Exception):  # noqa: B017 - not available: nothing was written
        await api.exports.open(job.id, actor=world.MEMBER)
