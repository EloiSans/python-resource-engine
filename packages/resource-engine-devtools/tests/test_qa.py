"""``resource-engine qa generate``: the generated permission test, ``--check``
and what is skipped."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Action, Resource, ResourceRegistry, hook
from resource_engine.authz import AuthzConfig, SystemRole
from resource_engine.domain import DomainError
from resource_engine_devtools.cli import main


@dataclass
class Ticket:
    title: str
    id: int | None = None


class TicketIn(BaseModel):
    title: str


class TicketOut(TicketIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class Close(Action):
    """Closes the ticket."""

    async def execute(self, ctx):
        return None


class TicketResource(Resource):
    """Support tickets."""

    model = Ticket
    schemas = {"create": TicketIn, "read": TicketOut}
    operations = ["list", "get", "create"]
    actions = [Close]


def registry(cls=TicketResource):
    registry = ResourceRegistry()
    registry.register(cls)
    registry.register_authz()
    return registry


SEED = [
    {
        "name": "Agents",
        "effect": "allow",
        "subjects": {"roles": ["agent"]},
        "actions": ["tickets:create", "tickets:action:close"],
    }
]


@pytest.fixture
def app(tmp_path, monkeypatch):
    module = type(sys)("qa_tickets_app")
    module.registry = registry()
    module.authz = AuthzConfig(system_roles=[SystemRole.admin(), SystemRole.viewer()])
    module.SEED_POLICIES = list(SEED)
    monkeypatch.setitem(sys.modules, "qa_tickets_app", module)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.resource-engine]\nregistry = "qa_tickets_app:registry"\n'
        'authz = "qa_tickets_app:authz"\npolicies = "qa_tickets_app:SEED_POLICIES"\n'
    )
    monkeypatch.chdir(tmp_path)
    return module


def _load(path):
    spec = importlib.util.spec_from_file_location("generated_permissions", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return vars(module)


async def _run(namespace):
    namespace["test_the_callers"]()
    for caller in namespace["OPERATIONS"]:
        await namespace["test_operations"](caller)
    for caller in namespace["FIELDS"]:
        await namespace["test_fields"](caller)


def test_the_generated_test_holds_the_matrix_and_passes(app, tmp_path, capsys):
    assert main(["qa", "generate"]) == 0
    path = tmp_path / "tests" / "generated" / "test_permissions.py"
    assert capsys.readouterr().out.splitlines() == [
        "tests/generated/test_permissions.py: written",
        "tests/generated/test_lifecycle.py: written",
        "tests/generated/test_properties.py: written",
    ]
    namespace = _load(path)
    assert list(namespace["OPERATIONS"]) == [
        "role:admin",
        "role:viewer",
        "role:agent",
        "authenticated",
        "anonymous",
    ]
    assert namespace["OPERATIONS"]["role:agent"] == {
        "tickets:action:close": "allowed",
        "tickets:create": "allowed",
        "tickets:get": "denied",
        "tickets:list": "denied",
    }
    assert namespace["OPERATIONS"]["role:viewer"]["tickets:get"] == "allowed"
    assert "Do not edit it" in namespace["__doc__"]
    asyncio.run(_run(namespace))


def test_a_changed_policy_fails_the_test_and_the_check(app, tmp_path, capsys):
    assert main(["qa", "generate"]) == 0
    assert main(["qa", "generate", "--check"]) == 0
    capsys.readouterr()

    app.SEED_POLICIES[0] = {**SEED[0], "actions": ["tickets:*"]}
    path = tmp_path / "tests" / "generated" / "test_permissions.py"
    with pytest.raises(AssertionError):
        asyncio.run(_run(_load(path)))
    assert main(["qa", "generate", "--check", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["up_to_date"] is False
    assert report["files"] == [
        {"type": "permissions", "path": "tests/generated/test_permissions.py", "status": "changed"},
        {"type": "lifecycle", "path": "tests/generated/test_lifecycle.py", "status": "unchanged"},
        {"type": "properties", "path": "tests/generated/test_properties.py", "status": "unchanged"},
    ]

    assert main(["qa", "generate"]) == 0
    asyncio.run(_run(_load(path)))


def test_without_authz_the_permissions_are_skipped(app, tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.resource-engine]\nregistry = "qa_tickets_app:registry"\n'
    )
    assert main(["qa", "generate", "--type", "permissions", "--check"]) == 0
    assert "permissions: skipped, no AuthzConfig" in capsys.readouterr().out
    assert main(["qa", "generate"]) == 0
    assert "permissions: skipped, no AuthzConfig" in capsys.readouterr().out
    assert sorted(p.name for p in (tmp_path / "tests" / "generated").iterdir()) == [
        "test_lifecycle.py",
        "test_properties.py",
    ]


def test_the_directory_comes_from_the_option_or_the_config(app, tmp_path):
    assert main(["qa", "generate", "--out", "checks"]) == 0
    assert (tmp_path / "checks" / "test_permissions.py").exists()
    with (tmp_path / "pyproject.toml").open("a") as f:
        f.write('\n[tool.resource-engine.qa]\ndirectory = "qa_tests"\n')
    assert main(["qa", "generate", "--type", "permissions"]) == 0
    assert (tmp_path / "qa_tests" / "test_permissions.py").exists()


async def _scenarios(namespace):
    namespace["test_the_scenarios"]()
    for scenario in namespace["EXPECTED"]:
        await namespace["test_scenario"](scenario)


@hook.before("create")
def titles_start_with_z(ctx):
    if not ctx.entity.title.startswith("Z"):
        raise DomainError("titles start with Z")


class PickyTickets(TicketResource):
    """Tickets whose titles start with Z."""

    name = "tickets"
    hooks = [titles_start_with_z]


def test_the_lifecycle_test_and_what_it_cannot_check(app, tmp_path, capsys):
    assert main(["qa", "generate", "--type", "lifecycle"]) == 0
    path = tmp_path / "tests" / "generated" / "test_lifecycle.py"
    capsys.readouterr()
    namespace = _load(path)
    assert namespace["EXPECTED"] == {
        "tickets:update:disabled": "RE-E003",
        "tickets:delete:disabled": "RE-E003",
        "tickets:get:unknown": "RE-E102",
        "tickets:create": "ok",
        "tickets:create:without:title": "RE-E101",
    }
    assert namespace["NOT_CHECKED"] == {}
    asyncio.run(_scenarios(namespace))

    app.registry = registry(PickyTickets)
    try:
        assert main(["qa", "generate", "--type", "lifecycle"]) == 0
        out = capsys.readouterr().out
        assert "  not checked: tickets:create: expected ok, got DomainError DOMAIN: titles" in out
        namespace = _load(path)
        assert "tickets:create" not in namespace["EXPECTED"]
        asyncio.run(_scenarios(namespace))

        module = type(sys)("qa_tickets_samples")
        module.SAMPLES = {"tickets:create": {"title": "Zebra"}}
        sys.modules["qa_tickets_samples"] = module
        with (tmp_path / "pyproject.toml").open("a") as f:
            f.write('\n[tool.resource-engine.qa]\nsamples = "qa_tickets_samples:SAMPLES"\n')
        assert main(["qa", "generate", "--type", "lifecycle"]) == 0
        namespace = _load(path)
        assert namespace["EXPECTED"]["tickets:create"] == "ok"
        assert namespace["NOT_CHECKED"] == {}
        assert "from qa_tickets_samples import SAMPLES as samples" in path.read_text()
        asyncio.run(_scenarios(namespace))
    finally:
        sys.modules.pop("qa_tickets_samples", None)


@hook.before("create")
def chokes_on_empty_titles(ctx):
    if not ctx.entity.title:
        raise IndexError("title")


class ChokingTickets(TicketResource):
    """Tickets whose hook fails on empty titles."""

    name = "tickets"
    hooks = [chokes_on_empty_titles]


def test_the_property_test_and_what_does_not_hold(app, tmp_path, capsys):
    with (tmp_path / "pyproject.toml").open("a") as f:
        f.write("\n[tool.resource-engine.qa]\nexamples = 15\n")
    assert main(["qa", "generate", "--type", "properties"]) == 0
    path = tmp_path / "tests" / "generated" / "test_properties.py"
    capsys.readouterr()
    namespace = _load(path)
    assert namespace["EXPECTED"] == {"tickets:create:valid": "ok", "tickets:create:any": "ok"}
    assert "Properties(registry, examples=15)" in path.read_text()
    namespace["test_the_properties"]()
    for name in namespace["EXPECTED"]:
        namespace["test_property"](name)

    app.registry = registry(ChokingTickets)
    assert main(["qa", "generate", "--type", "properties"]) == 0
    out = capsys.readouterr().out
    assert "  does not hold: tickets:create:valid: create raised IndexError: title for " in out
    namespace = _load(path)
    assert list(namespace["NOT_CHECKED"]) == ["tickets:create:valid"]
    assert main(["qa", "generate", "--type", "properties", "--check"]) == 0


JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="4">
<testcase classname="tests.generated.test_permissions" name="test_the_callers" />
<testcase classname="tests.generated.test_lifecycle" name="test_scenario[tickets:create]" />
<testcase classname="tests.generated.test_lifecycle" name="test_scenario[tickets:get:unknown]">
<failure message="assert 'RE-E102' == 'ok'">long traceback</failure></testcase>
<testcase classname="tests.test_rules" name="test_rule"><skipped message="later" /></testcase>
</testsuite></testsuites>
"""


def test_the_report_groups_the_cases_and_keeps_what_is_not_checked(app, tmp_path, capsys):
    generated = tmp_path / "tests" / "generated"
    generated.mkdir(parents=True)
    (generated / "test_permissions.py").write_text("")
    (generated / "test_lifecycle.py").write_text(
        'EXPECTED = {}\nNOT_CHECKED = {"tickets:close": "expected ok, got RE-E201"}\n'
    )
    (tmp_path / "build" / "qa").mkdir(parents=True)
    (tmp_path / "build" / "qa" / "junit.xml").write_text(JUNIT)
    assert main(["qa", "report", "--json"]) == 1  # a failure
    report = json.loads(capsys.readouterr().out)
    assert report["totals"] == {
        "tests": 4,
        "passed": 2,
        "failed": 1,
        "skipped": 1,
        "not_checked": 1,
    }
    kinds = {k["kind"]: k for k in report["kinds"]}
    assert kinds["permissions"]["passed"] == 1
    assert kinds["lifecycle"]["failed"] == [
        {"name": "test_scenario[tickets:get:unknown]", "message": "assert 'RE-E102' == 'ok'"}
    ]
    assert kinds["lifecycle"]["not_checked"] == [
        {"name": "tickets:close", "reason": "expected ok, got RE-E201"}
    ]
    assert kinds["properties"]["present"] is False
    assert kinds["other"]["skipped"] == 1
    assert main(["qa", "report"]) == 1
    out = capsys.readouterr().out
    assert "  FAILED test_scenario[tickets:get:unknown]: assert 'RE-E102' == 'ok'" in out
    assert "properties: not generated (tests/generated/test_properties.py)" in out
    assert "  not checked: tickets:close: expected ok, got RE-E201" in out


def test_the_report_needs_a_junit_file(app, capsys):
    assert main(["qa", "report"]) == 2
    assert "Run: resource-engine qa run" in capsys.readouterr().out


API_APP = """
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class Thing(BaseModel):
    name: str


def build():
    app = FastAPI()

    @app.get("/things/{name}", response_model=Thing)
    def thing(name: str):
        return {"name": name}

    @app.get("/broken")
    def broken():
        return JSONResponse({"oops": True}, status_code=500)

    return app, {"X-Test": "yes"}
"""


def test_the_api_test_is_opt_in_and_lists_what_does_not_answer_as_documented(
    app, tmp_path, monkeypatch, capsys
):
    pytest.importorskip("schemathesis")
    assert main(["qa", "generate", "--type", "api"]) == 0
    assert "api: skipped, opt-in: set [tool.resource-engine.qa] api" in capsys.readouterr().out

    (tmp_path / "qa_api_app.py").write_text(API_APP)
    monkeypatch.syspath_prepend(str(tmp_path))
    with (tmp_path / "pyproject.toml").open("a") as f:
        f.write('\n[tool.resource-engine.qa]\napi = "qa_api_app:build"\napi_examples = 3\n')
    assert main(["qa", "generate", "--type", "api"]) == 0
    out = capsys.readouterr().out
    assert "  does not answer as documented: GET /broken: ST101 Server error | answered 500" in out
    path = tmp_path / "tests" / "generated" / "test_api.py"
    namespace = _load(path)
    assert namespace["EXPECTED"] == {"GET /things/{name}": "ok"}
    assert list(namespace["NOT_CHECKED"]) == ["GET /broken"]
    assert "ApiChecks(build_app, examples=3)" in path.read_text()
    namespace["test_the_operations"]()
    namespace["test_operation"]("GET /things/{name}")
    assert main(["qa", "generate", "--type", "api", "--check"]) == 0


LITERAL_APP = """
from fastapi import FastAPI
from fastapi.responses import JSONResponse

TRAP = "zz-literal-in-the-code"


def build():
    app = FastAPI()

    @app.get("/echo/{name}")
    def echo(name: str):
        if name == TRAP:  # only a literal borrowed from this module reaches it
            return JSONResponse({"oops": True}, status_code=500)
        return {"name": name}

    return app
"""


def test_the_api_checks_do_not_borrow_literals_from_the_code(tmp_path, monkeypatch):
    # Schemathesis draws literals found in the app's modules; the generated test
    # would then change with unrelated code (a version string), so it doesn't.
    pytest.importorskip("schemathesis")
    from resource_engine_fastapi.testing import ApiChecks

    (tmp_path / "qa_literal_app.py").write_text(LITERAL_APP)
    monkeypatch.syspath_prepend(str(tmp_path))
    from qa_literal_app import build  # type: ignore[import-not-found]

    checks = ApiChecks(build, examples=50)
    assert checks._schema(build()).config.analysis.constants.enabled is False
    assert checks.check("GET /echo/{name}") == "ok"


@pytest.mark.parametrize(
    "text",
    [
        "plain",
        "it's",
        'say "hi"',
        """curl -d '{"a": "b"}' 'http://x?q=1'""",
        """both ' and " once""",
        "back\\slash, tab\t, lines\r\n, nul\x00, bell\x07,  , �, \U0001f600",
    ],
)
def test_strings_are_rendered_as_ruff_format_writes_them(text):
    import ast
    import subprocess

    from resource_engine_devtools.qa.render import literal

    source = f"VALUE = {literal({'key': text})}\n"
    assert ast.literal_eval(source.split(" = ", 1)[1]) == {"key": text}
    formatted = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "-"],
        input=source,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert formatted == source


def test_the_pact_test_is_opt_in_and_writes_the_consumer_contract(app, tmp_path, capsys):
    pytest.importorskip("pact")
    from resource_engine_http import RestEndpoint

    assert main(["qa", "generate", "--type", "pact"]) == 0
    assert "pact: skipped, opt-in: set [tool.resource-engine.qa] pact" in capsys.readouterr().out

    app.endpoints = {"tickets": RestEndpoint.for_dataclass(Ticket, "/tickets")}
    with (tmp_path / "pyproject.toml").open("a") as f:
        f.write(
            '\n[tool.resource-engine.qa]\npact = "qa_tickets_app:endpoints"\n'
            'pact_consumer = "desk"\npact_provider = "tickets-service"\n'
        )
    assert main(["qa", "generate", "--type", "pact"]) == 0
    path = tmp_path / "tests" / "generated" / "test_pact.py"
    namespace = _load(path)
    names = ["tickets:get", "tickets:get:missing", "tickets:list", "tickets:create"]
    assert namespace["EXPECTED"] == dict.fromkeys(names, "ok")
    assert namespace["NOT_CHECKED"] == {}
    namespace["test_the_interactions"]()
    namespace["test_interaction"]("tickets:create")
    namespace["test_the_pact_file"]()
    pact = json.loads((tmp_path / "build" / "pacts" / "desk-tickets-service.json").read_text())
    assert len(pact["interactions"]) == 4
    assert main(["qa", "generate", "--type", "pact", "--check"]) == 0
    # not a default kind: the default generation leaves it out
    assert main(["qa", "generate", "--check"]) == 1  # the others are not generated here
