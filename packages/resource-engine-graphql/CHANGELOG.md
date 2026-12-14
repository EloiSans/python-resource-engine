# Changelog: resource-engine-graphql

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

- Actions with `load_permission = None` return `JSON` rather than the record's type
- Fixed: an error naming a UUID id (a 404) failed to serialise
- Needs `resource-engine` 0.1.7 or later

- `mount_graphql(authenticator=...)` without `actor_dependency` now signs in HTTP requests with that authenticator too (401 without a token when `auth_required`). Before, GraphQL over HTTP ran them anonymously. **Breaking** for apps that relied on it
- `mount_graphql(security=)` applies `GraphQLLimits` and `WebSocketLimits`: alias, field and token limits, introspection off (and no `/schema.graphql`), WebSocket message size (1009), idle timeout (1001), token expiry (4401) and connection caps (1013, 4429) ([security](https://eloisans.github.io/python-resource-engine/security.html#graphql))
- Depth and cost are measured once per fragment: queries reusing a fragment many times no longer take exponential time
- Dry runs: Write mutations take `dryRun: Boolean`, and the response's `extensions.dryRun.events` lists the events each would publish ([dry runs](https://eloisans.github.io/python-resource-engine/dry-runs.html))

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- GraphQL adapter: schema generated from the resources, batched relations, subscriptions, cost limits, persisted queries, `mount_graphql`
- Lists take `search`, and filters take operator fields (`amountGte`, `statusIn`)
