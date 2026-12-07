# Upgrading

`resource-engine upgrade` tells an application what changes for it between
two versions of the engine, and makes the mechanical changes itself.

```bash
uv run resource-engine upgrade                 # what changes, and where
uv run resource-engine upgrade --fix           # rewrite what can be rewritten
uv run resource-engine upgrade --check         # in CI: exit 1 while a rewrite is pending
```

```text
resource-engine 0.1.2 → 0.2.0

[fixable] foo-moved (resource-engine 0.2.0)
  Foo moved to resource_engine.new as Bar.
  - app/billing.py:3: imports resource_engine.old.Foo

[review] transition-order (resource-engine 0.1.4)
  A transition the record's state doesn't have is refused with TransitionNotAllowed
  (RE-E201) before the before_transition hooks run. ...
  - by hand: app/hooks.py:41: invoices: before_transition:approve hook check_signature

run resource-engine upgrade --fix to rewrite the fixable ones
```

## Which versions

Each change belongs to the release that made it. The command shows the
changes after the version upgraded **from** and up to the version upgraded
**to**:

- **From:** `--from 0.1.2`, or `--from resource-engine=0.1.2` for one
  package (repeatable). By default, the lowest version the project's
  `pyproject.toml` allows (`resource-engine>=0.1.2` gives `0.1.2`). Raise
  that bound once the upgrade is done, and the report is empty again.
- **To:** `--to 0.2.0`. By default, the installed version.
  `--to unreleased` adds the changes not released yet, for those who follow
  the main branch.

A package with neither is left out, and the report says so.

## What it changes

| Kind | Example | `--fix` |
|---|---|---|
| A module or a name moved | `from resource_engine.old import Foo` | Rewrites the import: `from resource_engine.new import Bar as Foo`. The rest of the file still says `Foo` and stays as it was, comments included. |
| A keyword argument was renamed | `ResourceManager(store, max_chain=5)` | Renames it in the calls to that name, whether imported by name, under an alias or through its module. |
| Behaviour changed | the order of a transition's checks | Nothing to rewrite. The report shows where the application may rely on the old behaviour: the imports of what changed, or what the registry shows (hooks, resources). |

Some uses of a moved name are left for a person, and marked `by hand`:
`import resource_engine.old` followed by `resource_engine.old.Foo()` would
need the import and every use changed together. The report gives each place.

Rewrites are text edits at the positions Python's parser gives, so nothing
else in the file moves. A multi-line `from` import that is rewritten becomes
one line; run your formatter after `--fix`. Folders such as `.venv`,
`node_modules`, `build` and hidden ones are skipped. A file that doesn't
parse is listed and left alone.

The command loads the registry (`[tool.resource-engine] registry`) when it
can, for the rules that read it. Without one, those rules find nothing, and
the others still work.

## In CI and for agents

- **CI:** `resource-engine upgrade --check` fails while something `--fix`
  would rewrite is left. Changes to review don't fail it: they need a
  person, once.
- **`--json`:** each change with its rule, version, link and places, as the
  other commands.
- **Agents:** the [development MCP server](ai.md#mcp-server) has an
  `upgrade_report` tool. It reads only; the rewrite is `--fix`, which the
  agent runs like any command.

## Writing a rule

The rules live in `resource_engine_devtools/upgrade/rules.py`, one per
change that can break an application: what [stability](stability.md) says
needs a changelog entry with how to migrate.

```python
Moved(
    id="foo-moved",
    package="resource-engine",
    version=UNRELEASED,  # set to the version on release
    summary="Foo moved to resource_engine.new as Bar.",
    doc="resources.html#foo",
    old="resource_engine.old:Foo",
    new="resource_engine.new:Bar",
)
```

- `Moved(old, new)`: `"module"` or `"module:Name"`.
- `KeywordRenamed(target, old, new)`: `target` is `"module:Name"`.
- `Review(uses=..., detect=...)`: `uses` lists names whose imports to
  report, and `detect` a function of the project (its sources and registry)
  that gives the places.

A test checks that every rule's version is a heading of its package's
changelog, `Unreleased` included. On release, set the version of the
package's unreleased rules (see [releasing](releasing.md#publishing-a-package)).
