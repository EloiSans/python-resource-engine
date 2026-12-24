"""``resource-engine upgrade`` (docs/upgrading.md): which rules apply between two
versions, the rewrites, what is left for a person, and the command."""

from __future__ import annotations

import importlib
import json
import re
import textwrap
from pathlib import Path

import pytest
from resource_engine_devtools.cli import main
from resource_engine_devtools.upgrade import (
    RULES,
    UNRELEASED,
    KeywordRenamed,
    Moved,
    Project,
    Review,
    applies,
    declared_versions,
    upgrade,
)

REPO = Path(__file__).resolve().parents[3]

MOVED_NAME = Moved(
    id="foo-moved",
    package="resource-engine",
    version="0.2.0",
    summary="Foo moved to resource_engine.new as Bar.",
    old="resource_engine.old:Foo",
    new="resource_engine.new:Bar",
)
MOVED_MODULE = Moved(
    id="old-module",
    package="resource-engine",
    version="0.2.0",
    summary="resource_engine.old is now resource_engine.new.",
    old="resource_engine.old",
    new="resource_engine.new",
)
KEYWORD = KeywordRenamed(
    id="max-chain",
    package="resource-engine",
    version="0.3.0",
    summary="ResourceManager(max_chain=) is now chain_limit=.",
    target="resource_engine:ResourceManager",
    old="max_chain",
    new="chain_limit",
)


def _project(tmp_path: Path, files: dict[str, str], registry: object = None) -> Project:
    for name, text in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(textwrap.dedent(text), encoding="utf-8")
    return Project.read([tmp_path], tmp_path, registry)


def _fixed(tmp_path: Path, files: dict[str, str], *rules: object) -> dict[str, str]:
    project = _project(tmp_path, files)
    upgrade(project, {"resource-engine": ("0.1.0", "0.9.0")}, fix=True, rules=rules)  # type: ignore[arg-type]
    project.write()
    return {name: (tmp_path / name).read_text(encoding="utf-8") for name in files}


# ------------------------------------------------------------------ versions


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("0.1.0", "0.2.0", True),  # up to and including the release
        ("0.2.0", "0.3.0", False),  # already on it
        ("0.1.0", "0.1.9", False),  # not there yet
        ("0.1.3", "0.2.0rc1", True),  # a pre-release counts as its release
        ("0.1", "0.2", True),
    ],
)
def test_which_rules_apply(start, end, expected):
    assert applies(MOVED_NAME, start, end) is expected


def test_unreleased_rules_need_to_unreleased():
    rule = Review(id="x", package="resource-engine", version=UNRELEASED, summary="")
    assert not applies(rule, "0.1.0", "0.9.0")
    assert applies(rule, "0.1.0", UNRELEASED)


def test_declared_versions():
    assert declared_versions(
        [
            "resource-engine[fastapi]>=0.1.2,<0.2",
            "resource_engine_devtools==0.1.1",
            "resource-engine-sqlalchemy~=0.1.0; python_version >= '3.12'",
            "httpx",
        ]
    ) == {
        "resource-engine": "0.1.2",
        "resource-engine-devtools": "0.1.1",
        "resource-engine-sqlalchemy": "0.1.0",
    }


# ------------------------------------------------------------------ rewrites


def test_a_moved_name(tmp_path):
    files = {
        "app/one.py": """\
            from resource_engine.old import Foo
            x = Foo()  # the rest of the file stays as it is
            """,
        "app/two.py": """\
            from resource_engine.old import A, Foo as F, B

            def build():
                from resource_engine.old import (
                    Foo,
                )
                return Foo
            """,
        "app/three.py": "from resource_engine.old import Other\n",
    }
    out = _fixed(tmp_path, files, MOVED_NAME)
    assert out["app/one.py"] == (
        "from resource_engine.new import Bar as Foo\n"
        "x = Foo()  # the rest of the file stays as it is\n"
    )
    assert out["app/two.py"].startswith(
        "from resource_engine.old import A, B\nfrom resource_engine.new import Bar as F\n"
    )
    assert "    from resource_engine.new import Bar as Foo\n    return Foo" in out["app/two.py"]
    assert out["app/three.py"] == files["app/three.py"]  # another name: left alone


def test_a_moved_module(tmp_path):
    files = {
        "a.py": "from resource_engine.old.parts import X  # kept\n",
        "b.py": "import resource_engine.old as legacy\n",
        "c.py": "import resource_engine.old\nresource_engine.old.Foo()\n",
        "d.py": "from resource_engine.older import Y\n",  # another module
    }
    project = _project(tmp_path, files)
    [finding] = upgrade(
        project, {"resource-engine": ("0.1.0", "0.2.0")}, fix=True, rules=[MOVED_MODULE]
    )
    project.write()
    assert (tmp_path / "a.py").read_text() == "from resource_engine.new.parts import X  # kept\n"
    assert (tmp_path / "b.py").read_text() == "import resource_engine.new as legacy\n"
    assert (tmp_path / "c.py").read_text() == files["c.py"]  # by hand
    assert (tmp_path / "d.py").read_text() == files["d.py"]
    assert [x.file for x in finding.manual] == ["c.py"]


def test_a_moved_name_used_through_its_module(tmp_path):
    project = _project(
        tmp_path, {"a.py": "import resource_engine.old\n\nresource_engine.old.Foo()\n"}
    )
    [finding] = upgrade(project, {"resource-engine": ("0.1", "0.2")}, rules=[MOVED_NAME])
    assert not finding.fixed
    assert [(x.file, x.line) for x in finding.manual] == [("a.py", 3)]


def test_a_renamed_keyword(tmp_path):
    files = {
        "a.py": """\
            from resource_engine import ResourceManager as RM
            import resource_engine as re

            label = "àéî"; m = RM(store, max_chain=5)
            n = re.ResourceManager(
                store,
                max_chain=3,
            )
            other(max_chain=1)  # not the engine's
            """,
        "b.py": "def f(max_chain=1):\n    return dict(max_chain=max_chain)\n",
    }
    out = _fixed(tmp_path, files, KEYWORD)
    assert 'label = "àéî"; m = RM(store, chain_limit=5)' in out["a.py"]  # byte columns
    assert "    chain_limit=3,\n" in out["a.py"]
    assert "other(max_chain=1)" in out["a.py"]
    assert out["b.py"] == files["b.py"]


def test_two_rules_on_one_import(tmp_path):
    """Edits that overlap are done one after the other, as the command does."""
    other = Moved(
        id="b",
        package="resource-engine",
        version="0.2.0",
        summary="",
        old="resource_engine.old:B",
        new="resource_engine.new:B",
    )
    files = {"a.py": "from resource_engine.old import Foo, B\n"}
    for _ in range(3):
        _fixed(tmp_path, files, MOVED_NAME, other)
        files = {"a.py": (tmp_path / "a.py").read_text()}
    text = files["a.py"]
    assert "from resource_engine.new import Bar as Foo" in text
    assert "from resource_engine.new import B" in text
    assert "resource_engine.old" not in text


def test_files_that_dont_parse_and_skipped_folders(tmp_path):
    project = _project(
        tmp_path,
        {
            "bad.py": "def (:\n",
            ".venv/lib.py": "from resource_engine.old import Foo\n",
            "node_modules/x.py": "from resource_engine.old import Foo\n",
        },
    )
    assert project.unreadable == ["bad.py"]
    assert project.sources == []


# ------------------------------------------------------------------ reviews


def test_a_review_by_its_imports(tmp_path):
    rule = Review(
        id="dry-runs",
        package="resource-engine",
        version="0.2.0",
        summary="",
        uses=("resource_engine:ResourceManager",),
    )
    project = _project(tmp_path, {"a.py": "x = 1\nfrom resource_engine import ResourceManager\n"})
    [finding] = upgrade(project, {"resource-engine": ("0.1", "0.2")}, rules=[rule])
    assert [(x.file, x.line) for x in finding.manual] == [("a.py", 2)]


APP = '''\
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict
from resource_engine import DomainError, Machine, Resource, ResourceRegistry, hook
from statemachine import State, StateMachine


class Flow(StateMachine):
    draft = State(initial=True)
    done = State(final=True)
    finish = draft.to(done)


@dataclass
class Task:
    title: str
    status: str | None = None
    id: int | None = None


class TaskIn(BaseModel):
    title: str


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    status: str


@hook.before("transition:finish")
def needs_a_title(ctx):
    """Refuses to finish a task without a title."""
    if not ctx.entity.title:
        raise DomainError("no title")


class TaskResource(Resource):
    """Tasks."""

    name = "tasks"
    model = Task
    schemas = {"create": TaskIn, "read": TaskOut}
    operations = ["list", "get", "create"]
    machines = {"flow": Machine(Flow, field="status")}
    hooks = [needs_a_title]


registry = ResourceRegistry()
registry.register(TaskResource)
'''


def test_the_transition_order_rule(tmp_path, monkeypatch):
    """The real rule finds the app's before_transition hooks, with their place."""
    (tmp_path / "upgrade_fixture_app.py").write_text(APP, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("upgrade_fixture_app")
    try:
        project = Project.read([tmp_path], tmp_path, module.registry)
        rule = next(r for r in RULES if r.id == "transition-order")
        [finding] = upgrade(project, {"resource-engine": ("0.1.3", UNRELEASED)}, rules=[rule])
        [where] = finding.manual
        assert where.file == "upgrade_fixture_app.py"
        assert APP.splitlines()[where.line - 1].startswith("@hook.before")
        assert "tasks: before_transition:finish hook needs_a_title" in where.text
        # nothing to review for a release before the change
        assert upgrade(project, {"resource-engine": ("0.1.3", "0.1.3")}, rules=[rule]) == []
    finally:
        importlib.sys.modules.pop("upgrade_fixture_app", None)  # type: ignore[attr-defined]


def test_the_api_keys_columns_rule(tmp_path):
    """Applications that register API keys are told about the new columns."""
    from resource_engine import ResourceRegistry

    rule = next(r for r in RULES if r.id == "api-keys-columns")
    versions = {"resource-engine-sqlalchemy": ("0.1.5", "0.2.0")}
    with_keys = ResourceRegistry()
    with_keys.register_authz()
    with_keys.register_api_keys()
    [finding] = upgrade(Project.read([tmp_path], tmp_path, with_keys), versions, rules=[rule])
    assert "authz_api_keys is registered" in finding.manual[0].text
    without = Project.read([tmp_path], tmp_path, ResourceRegistry())
    assert not any(f.manual for f in upgrade(without, versions, rules=[rule]))


def test_the_request_validation_errors_rule(tmp_path):
    """Applications that mount the FastAPI routes are told about the new 422 body."""
    rule = next(r for r in RULES if r.id == "request-validation-errors")
    versions = {"resource-engine-fastapi": ("0.1.5", "0.2.0")}
    app = "from resource_engine_fastapi import mount_resources\n"
    [finding] = upgrade(_project(tmp_path, {"app.py": app}), versions, rules=[rule])
    assert [(x.file, x.line) for x in finding.manual] == [("app.py", 1)]
    other = _project(tmp_path / "other", {"app.py": "x = 1\n"})
    assert not any(f.manual for f in upgrade(other, versions, rules=[rule]))


def test_the_per_slot_uploads_rule(tmp_path):
    """Applications with document slots are told their upload operations changed."""
    from dataclasses import dataclass

    from pydantic import BaseModel, ConfigDict
    from resource_engine import DocumentSlot, Resource, ResourceRegistry

    @dataclass
    class Scan:
        title: str
        id: int | None = None

    class ScanIn(BaseModel):
        title: str

    class ScanOut(ScanIn):
        model_config = ConfigDict(from_attributes=True)
        id: int

    class ScanResource(Resource):
        """Scans."""

        model = Scan
        schemas = {"create": ScanIn, "read": ScanOut}
        operations = ["get", "create"]
        documents = [DocumentSlot("pdf", upload="api")]

    rule = next(r for r in RULES if r.id == "per-slot-uploads")
    versions = {"resource-engine-fastapi": ("0.2.2", "0.3.0")}
    registry = ResourceRegistry()
    registry.register(ScanResource)
    [finding] = upgrade(Project.read([tmp_path], tmp_path, registry), versions, rules=[rule])
    assert "scans: document slots pdf" in finding.manual[0].text
    without = Project.read([tmp_path], tmp_path, ResourceRegistry())
    assert not any(f.manual for f in upgrade(without, versions, rules=[rule]))


# ------------------------------------------------------------------ the rules


def _headings(package: str) -> set[str]:
    text = (REPO / "packages" / package / "CHANGELOG.md").read_text(encoding="utf-8")
    return set(re.findall(r"^## (\S+)", text, re.MULTILINE))


def test_every_rule_has_its_release():
    """A rule's version is a heading of its package's changelog; an unreleased
    one needs an Unreleased section with entries (on release, set its version)."""
    for rule in RULES:
        headings = _headings(rule.package)
        expected = "Unreleased" if rule.version == UNRELEASED else rule.version
        assert expected in headings, f"{rule.id}: no '## {expected}' in {rule.package}"
        assert rule.summary and re.fullmatch(r"[a-z0-9-]+", rule.id)
    assert len({r.id for r in RULES}) == len(RULES)


# ------------------------------------------------------------------ the command


def test_the_command(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "app"\ndependencies = ["resource-engine>=0.1.0"]\n'
        '[tool.resource-engine]\npaths = ["."]\n',
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text("from resource_engine.old import Foo\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("resource_engine_devtools.upgrade.RULES", [MOVED_NAME])
    monkeypatch.setattr("resource_engine_devtools.upgrade.rules.RULES", [MOVED_NAME])

    assert main(["upgrade", "--to", "0.2.0"]) == 0
    out = capsys.readouterr().out
    assert "resource-engine 0.1.0 → 0.2.0" in out  # from pyproject's lower bound
    assert "[fixable] foo-moved" in out and "app.py:1" in out and "--fix" in out

    assert main(["upgrade", "--to", "0.2.0", "--check", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["findings"][0]["fixable"][0]["file"] == "app.py"

    assert main(["upgrade", "--to", "0.2.0", "--from", "0.2.0"]) == 0  # already there
    assert "Nothing to change." in capsys.readouterr().out

    assert main(["upgrade", "--to", "0.2.0", "--fix"]) == 0
    assert "rewrote app.py" in capsys.readouterr().out
    assert (tmp_path / "app.py").read_text() == "from resource_engine.new import Bar as Foo\n"
    assert main(["upgrade", "--to", "0.2.0", "--check"]) == 0


def test_the_command_without_a_version(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "app"\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["upgrade", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == [
        "resource-engine: no --from and no version in pyproject.toml",
        "resource-engine-fastapi: no --from and no version in pyproject.toml",
        "resource-engine-sqlalchemy: no --from and no version in pyproject.toml",
    ]
