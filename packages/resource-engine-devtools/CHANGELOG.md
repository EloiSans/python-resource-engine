# Changelog: resource-engine-devtools

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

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
