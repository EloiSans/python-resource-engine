# Changelog: resource-engine-mcp

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

- List tools advertise the largest page `ResourceLimits.max_page_size` allows (the `limit` argument's maximum and default)
- Dry runs: Write tools take a `dry_run` argument, and their answer says nothing was saved and which events the real call would publish ([dry runs](https://eloisans.github.io/python-resource-engine/dry-runs.html))

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- MCP server: every operation as a tool for AI agents, over stdio or Streamable HTTP with bearer tokens
- List and export tools take `search`, and `filters` takes `field[op]` keys
