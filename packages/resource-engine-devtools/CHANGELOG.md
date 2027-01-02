# Changelog: resource-engine-devtools

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

- `inspect` shows the timers of each state machine, and for a process its correlation field and the events it reacts to: handler, key, payload and whether the event starts an instance. In `--json` (and the MCP tool): `state_machines[].timers` and `process`, `null` for other resources
- The AI skill shows typed actions (`Action[Invoice, ApplyDiscount]`) and process steps (`ProcessStep[PaymentRead, PaymentReceived]`), which need the `resource-engine` release that makes them generic

## 0.1.10 (2026-12-24)

- The TypeScript client finds document uploads in each slot's own operations, as `resource-engine-fastapi` now documents them; `attach`, `requestUpload` and `upload` keep their `slot` argument, typed as the slots that take that kind of upload (`upload` to a slot that only takes uploads through the API no longer compiles)
- `resource-engine upgrade` lists the resources with document slots when upgrading `resource-engine-fastapi` to 0.3.0, whose upload operations are per slot (`per-slot-uploads`)
- Needs `resource-engine` 0.1.10 or later

## 0.1.9 (2026-12-15)

- `docs site` and `docs generate` write a consumed events page (`consumed-events`): the types the `[tool.resource-engine] consumers` receive, by consumer, under their real names (only the anchors are sanitized), with their description, handlers, version, fields and JSON schema. The published events page lists only the events the application publishes; it showed consumed types too, under sanitized names. `i18n extract` takes the consumers' texts. Needs `resource-engine` 0.1.9 or later ([documentation site](https://eloisans.github.io/python-resource-engine/docs-site.html#consumed-events))

## 0.1.8 (2026-12-15)

- `qa generate` can write `tests/generated/test_pact.py`: the consumer contract (Pact) of the application's REST repositories (`resource_engine_http.testing.PactContract`); running it writes the Pact file for the provider. Opt-in: `[tool.resource-engine.qa] pact` names the endpoints, `pact_consumer` and `pact_provider` the sides, `pact_directory` where the file goes. Interactions a repository doesn't keep are listed, never asserted ([consumer contracts](https://eloisans.github.io/python-resource-engine/qa.html#consumer-contracts-pact))
- `qa generate` can write `tests/generated/test_api.py`: the HTTP API against its own OpenAPI document, with Schemathesis (`resource_engine_fastapi.testing.ApiChecks`). Opt-in: `[tool.resource-engine.qa] api` names a factory of the app for tests, `api_examples` the requests per operation. Operations that don't answer as documented are listed with the request that shows it, never asserted. `qa generate` and `qa run` leave the kind out while it isn't configured ([API contract](https://eloisans.github.io/python-resource-engine/qa.html#api-contract))
- `qa run` runs the generated tests (and other paths) with pytest and reports per kind what passed, what failed and what is not checked: the `NOT_CHECKED` entries, never asserted, with their reason. It writes `build/qa/junit.xml` (with a `resource-engine qa: not checked` suite of skipped cases, for CI dashboards) and `build/qa/report.json`. `--strict` fails while something is not checked. `qa report` gives the same report from a JUnit file already written. MCP tools `qa_run` and `qa_report` ([running and reporting](https://eloisans.github.io/python-resource-engine/qa.html#running-and-reporting))
- `qa generate` writes `tests/generated/test_properties.py`: the properties of `resource_engine.testing.Properties`, checked with Hypothesis. Properties that don't hold are listed with their counterexample, never asserted. `[tool.resource-engine.qa] examples` sets the inputs each one tries. Skipped without Hypothesis. While generating, the engine's error logs are silenced: the failures are the report ([generated tests](https://eloisans.github.io/python-resource-engine/qa.html#properties))
- `qa generate` writes `tests/generated/test_lifecycle.py` too: the lifecycle scenarios of every resource and state machine (`resource_engine.testing.Lifecycle`). Scenarios that don't end as declared when generated are listed as not checked, with what happened, never asserted. `[tool.resource-engine.qa] samples` and `manager` give valid inputs and services ([generated tests](https://eloisans.github.io/python-resource-engine/qa.html#lifecycle))
- `qa generate`: tests generated from the declarations, to commit and never edit. The first kind, `permissions`, writes `tests/generated/test_permissions.py` with every caller's permission matrix (operations and fields) from `authz` and the seed `policies`, and tests the authorizer against it. `--check` fails in CI while a generated file is out of date; `--out`, `[tool.resource-engine.qa] directory` and `--type` choose where and what. The development MCP server offers it as `qa_generate` ([generated tests](https://eloisans.github.io/python-resource-engine/qa.html))
- `check` RE-C004 lists the operations through `resource_engine.testing.application_operations`, the same list the generated tests use
- Needs `resource-engine` 0.1.8 or later

## 0.1.7 (2026-12-14)

- `upgrade` rule `request-validation-errors`: applications that mount the FastAPI routes are told that FastAPI's validation errors now answer as RE-E101 (`resource-engine-fastapi` 0.2.0)

## 0.1.6 (2026-12-11)

- `check` reports `ctx.repository("x")` calls in hooks and actions (and the functions they call) whose name no registered resource has, reads included (RE-C013): the engine only failed when the call ran
- `check` reports, once, that the application requests emails while `[tool.resource-engine] templates` isn't set, so their templates go unchecked until sent (RE-C014). Set `templates`, or accept it in `[tool.resource-engine.check.ignore]` when another service renders them

## 0.1.5 (2026-12-09)

- `check` has a new rule that fails the build, RE-C012 (below): after upgrading, a project with `[tool.resource-engine] metadata` set sees one finding per `Listing` field without an index. Add the indexes in a migration, or accept the ones not worth it in `[tool.resource-engine.check.ignore]` ([accepting a finding](https://eloisans.github.io/python-resource-engine/devtools.html#accepting-a-finding))
- `check` reports the fields lists filter or sort by (`Listing`) that no index serves, and the tenant column of tenant-scoped resources (RE-C012, with `[tool.resource-engine] metadata`; it creates none)
- RE-C011 accepts an index that leads with the columns the `related` condition fixes (equalities in its `where`, and the related resource's tenant column) before the `on` columns, such as the `(user_id, project_id)` index the permissions page recommends; it reported that one as missing. Its hint suggests that index
- `check` findings can be accepted with a reason in `[tool.resource-engine.check.ignore]`, one table per rule from the finding's target (`"invoices.amount"`, `"invoices:delete"`, a function or class name; a key also covers the targets it starts) to the reason. `check` lists each accepted finding with its reason, and the ignores that matched nothing, without failing on them. An ignore without a reason, for an unknown rule, or for RE-C005 or RE-C010 (which the engine refuses at start) is a configuration error (exit 2). Every finding has a `target` in `--json`. RE-C012 reports one finding per field. The skill and the `AGENTS.md` block tell agents not to add ignores on their own

## 0.1.4 (2026-12-09)

- Needs `resource-engine` 0.1.5 or later
- `related` conditions in seed policies: `check` reports conditions the engine would refuse (RE-C010) and `on` columns without an index (RE-C011, with `[tool.resource-engine] metadata`; it creates none). The permissions page of the generated docs gets one sentence per such policy, with the same warning, and `graph` an "access" edge from the record to the related resource, labelled with the policy. In English, Catalan and Spanish
- Documentation, after a third review: resource pages list an `after_commit` hook limited to some operations in their steps ("after the `approve` transition is committed"), and say of unlimited ones that they run after every change and decide in their code whether they act. The field table adds each field's default and limits (`ge`, `max_length`, `pattern`…), and notes the fields that are read-only, changed by transitions or restricted, showing those columns only when a field has one. The operations table links each write to its steps or says what it does when nothing else runs, and the state machines page links each transition to them. The integrations page names the other system as `@external_effect("…")` does. The events page is translated too. In English, Catalan and Spanish ([documentation site](https://eloisans.github.io/python-resource-engine/docs-site.html))
- `docs site` lists on stderr, per language, the application's texts it used that have no translation yet (`untranslated` with `--json`), and `--strict` fails when there are any. `i18n extract` takes the names `@external_effect("…")` gives other systems
- `resource-engine i18n extract --check` writes nothing and exits 1 when `messages.pot` lacks texts of the code or keeps old ones, so a text added since the last extraction no longer shows untranslated on the other languages' pages while `status --strict` passes. The application's description (`[tool.resource-engine.asyncapi] description`) is extracted too
- Documentation: the home page opens with the application's name and description (from `[tool.resource-engine.asyncapi]`), links to its business areas and to the other pages; resource pages open with links to their sections; the actors are told apart from the system roles, with a link to the permission matrix; the steps say that operations not listed only validate, save and commit. In English, Catalan and Spanish
- The documentation reads as an application reference, still built only from what the code declares. The catalogue opens with the application in numbers and groups resources by their `Business area:` (in the menu too). Resource pages get a table of the record's fields and which ones creating it needs, and each transition shows its permission and links to its steps. The dependencies page separates the data relations from the events and code. A jobs page lists the worker's jobs and schedules (`[tool.resource-engine] worker`), and an integrations page the calls to other systems read from hooks, actions and consumers. On the site, state diagrams are clickable (a state or transition shows its row), dependency diagrams open or filter by a node, long sections fold and long tables get a filter. `--source-url` (or `[tool.resource-engine] source_url`) adds a Code section linking each part to its line. `docs validate` reports links that point nowhere (RE-D012). All in English, Catalan and Spanish ([documentation site](https://eloisans.github.io/python-resource-engine/docs-site.html))
- `resource-engine scaffold slot --extension .pdf` (and the `scaffold_slot` MCP tool's `extensions`) limits the slot's file names; `inspect`, the generated docs and the AI context show them. The TypeScript client knows RE-E609
## 0.1.3 (2026-12-07)

- Needs `resource-engine` 0.1.4 or later
- Upgrades: `resource-engine upgrade [PATHS] [--from VERSION] [--to VERSION] [--fix] [--check]` lists the changes between two engine versions that affect the application, each with where it applies: moved modules and names and renamed keyword arguments, which `--fix` rewrites in place (comments and formatting kept), and changes of behaviour to review. `--from` defaults to the lowest version `pyproject.toml` allows, `--to` to the installed one (`unreleased` for changes not released yet). `--check` exits 1 while a rewrite is pending. The development MCP server has an `upgrade_report` tool ([upgrading](https://eloisans.github.io/python-resource-engine/upgrading.html))
- TypeScript client: `resource-engine client typescript [--out FILE] [--check FILE]` writes one dependency-free file (it uses `fetch`) from the app's OpenAPI document and the resources: an object per resource with only its enabled operations, records whose state fields are the machine's states, the transitions each state has, transitions and actions with their inputs, typed `where` filters and `orderBy`, `listAll`, dry runs (`{ result, events }`), versions (`If-Match`), idempotency keys and an `ApiError` with the engine's codes. Files (`documents.list`, `attach`, `upload` straight to the store, `detach`, `client.documents.content`), printouts, exports (`exportFile`, `startExport`, `client.exports.wait`) are typed too. The development MCP server has a `typescript_client` tool ([TypeScript client](https://eloisans.github.io/python-resource-engine/typescript-client.html))
- GraphQL contract check: `resource-engine docs graphql [--out FILE] [--check PUBLISHED]` prints the schema from `[tool.resource-engine] graphql` and compares it with the published SDL. Removed types and fields (unless deprecated and past their sunset), changed types and newly required arguments fail; new enum values and changed defaults are warnings. In Python, `graphql_breaking_changes` and `graphql_dangerous_changes`; the development MCP server has a `graphql` tool ([contracts](https://eloisans.github.io/python-resource-engine/contracts.html#graphql-never-break-your-clients))
- Dependency graph: `resource-engine graph [--around RESOURCE] [--depth N] [--format text|mermaid|json]` shows how resources depend on each other, on events, consumers and templates: references, many-to-many links, views, subtypes, process reactions, consumers, emails and documents, plus what hooks, actions and handlers read or write in other resources (read from the code). The generated docs and site get a Dependencies page and a diagram on each resource page, in English, Catalan and Spanish; the AI context gets `uses:` and `used_by:` lines; the development MCP server offers a `graph` tool and the `resource-engine://graph` resource ([dependency graph](https://eloisans.github.io/python-resource-engine/dependencies.html))
- The AI skill explains dry runs (`dry_run=True`, `ctx.dry_run`) and lists RE-E013

## 0.1.2 (2026-12-06)

- Needs `resource-engine` 0.1.3 or later
- Generated docs and the AI context list each resource's follow-up transitions (`Then`), in English, Catalan and Spanish
- `resource-engine worker --once --job NAME` runs only the jobs named, for an outside scheduler
- Generated docs and the AI context say when a resource's records have an owner (`Access(owner_field=...)`), in English, Catalan and Spanish

## 0.1.1 (2026-12-05)

Documentation only: no change to the code's behaviour.

- The README lists every `resource-engine` command and links to the [documentation site](https://eloisans.github.io/python-resource-engine/)
- The Documentation link points to the documentation site

## 0.1.0 (2026-12-05)

First release.

- `resource-engine` CLI: inspect, check (architecture and hook/effect lints), docs and AsyncAPI, AI skill and context (`ai install`, `ai sync`), scaffold (modules and every part of one, consumers), worker, development MCP server (`[mcp]`)
