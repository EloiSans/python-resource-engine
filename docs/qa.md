# Generated tests

Your declarations already say a lot about how the application should behave:
who may perform each operation, which fields each caller may see.
`resource-engine qa generate` turns them into pytest modules. You commit them
next to your own tests, and they fail when the behaviour stops matching what
was committed.

```bash
resource-engine qa generate          # write tests/generated/
resource-engine qa generate --check  # in CI: fail while one is out of date
```

The generated files are not meant to be edited. When you change the
declarations on purpose, run the command again and review the diff, as you
would review a change to the code. The diff of a generated file is a short
summary of what your change does. `--check` keeps the files honest in CI:
it fails when the declarations changed and the files weren't regenerated.

Generated tests state only what follows from your declarations. They never
guess a business rule. What they can't decide, they mark for your own tests.

| Option | Default |
|---|---|
| `--out DIR` | `[tool.resource-engine.qa] directory`, else `tests/generated` |
| `--type KIND` | every kind (repeatable) |
| `--check` | write nothing; exit with 1 when a file is new or changed |
| `--json` | one JSON document: each file's `type`, `path` and `status` |

A kind of test whose inputs the application doesn't configure is reported as
`skipped`, with the reason, and doesn't fail `--check`.

## Permissions

`tests/generated/test_permissions.py` holds the permission matrix: what each
kind of caller may do, as the engine's authorizer decides. It is built from:

- the system roles of `[tool.resource-engine] authz` (an `AuthzConfig`);
- the seed policies of `[tool.resource-engine] policies`, the same ones
  `check` reads for RE-C004.

The callers are:

- `role:<name>`: every system role, and every role a policy names;
- `group:<name>` and `user:<id>`: every group or user a policy names;
- `authenticated`: a signed-in caller with no role, which covers policies for
  `everyone`;
- `anonymous`: nobody signed in.

For each caller the file lists:

- **Operations:** every operation of your resources is `allowed`,
  `conditional` or `denied`. That covers CRUD, transitions, actions and
  documents, as [permissions](permissions.md#actions) names them.
  `conditional` means a grant applies only to some records or inputs (a
  policy condition). Which records meet it is for your own tests, with
  records that do and don't.
- **Fields:** per resource, the fields that are `hidden`, `readonly` or
  `conditional` for the caller. Resources where every field is open are left
  out.

```python
OPERATIONS = {
    "role:approver": {
        "invoices:get": "conditional",
        "invoices:transition:approve": "conditional",
        "invoices:transition:pay": "denied",
        ...
    },
    ...
}
FIELDS = {
    "role:viewer": {
        "invoices": {"hidden": ["notes"], "readonly": ["notes"], "conditional": ["amount"]},
    },
    ...
}
```

The tests build a `PolicyAuthorizer` from the same roles and policies and
compare its answers with the matrix. A grant you add or remove fails them
until the file is regenerated: removing `invoices:transition:pay` from the
issuers' policy, for example, turns one line of the matrix from `allowed` to
`denied`. The diff shows exactly that line.

What the matrix does not cover:

- **Policies created at run time.** They are data in your database, so only
  the seed counts, as for RE-C004.
- **External policy engines.** OPA, Cedar and OpenFGA keep their policies
  outside the application; test those with the engine's own tools.
- **The interfaces.** Every interface applies the same decision, which the
  engine's own conformance suite checks (see
  [permissions](permissions.md#conformance)).

### In Python

`resource_engine.testing.PermissionMatrix` is the helper the generated file
uses; your own tests can use it too:

```python
from resource_engine.testing import PermissionMatrix

matrix = PermissionMatrix(registry, authz, SEED_POLICIES)
matrix.callers()  # ["role:admin", ..., "anonymous"]
await matrix.operations("role:approver")  # {"invoices:get": "conditional", ...}
await matrix.fields("role:viewer")  # {"invoices": {"hidden": ["notes"], ...}}
matrix.principal("role:approver")  # the Principal that stands for the caller
```

## For coding agents

The development MCP server offers the command as `qa_generate` (`check`,
`types`), so an agent can regenerate the tests after changing roles, policies
or operations, and read which files changed. See [AI assistance](ai.md).
