# Changelog: resource-engine-http

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

- `GuardedTransport` and `guarded_client(policy)`, httpx within an `OutboundPolicy`: every address checked, redirects included, connections pinned to the checked address ([SSRF](https://eloisans.github.io/python-resource-engine/security.html#ssrf))
First release (0.1.0.dev0 is a development version, not on PyPI yet).

- REST and SOAP repositories, webhook publisher, audit exporter, OAuth2 client credentials
