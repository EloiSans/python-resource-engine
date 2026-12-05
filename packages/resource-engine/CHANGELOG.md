# Changelog: resource-engine

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- Core: `Resource`, registry, hooks, `ResourceManager`, documents, messaging, ports, in-memory adapters
- The public API is defined ([stability](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md#public-api)): every public module has an `__all__`, and `resource_engine.integration` gathers what the packages built on the engine need from its internals
- Search and filter operators on lists: `Listing(searchable=[...])` and `ListQuery(search=...)`, `field[gte]`-style filters, the `icontains` condition operator
