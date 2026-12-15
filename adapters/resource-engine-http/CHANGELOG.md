# Changelog: resource-engine-http

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

- `resource_engine_http.testing.PactContract`: what the application's REST repositories need of the services behind them, as a Pact consumer contract derived from the declarations (paths and methods from each `RestEndpoint`, bodies from the schemas, values matched by type, provider states `"<resource> <id> exists"`). `check(name)` runs the real repository against Pact's mock server; `write(directory)` writes the Pact file. Extra `pact` (`pact-python`). Pact's usage statistics are off unless `PACT_DO_NOT_TRACK` is set ([consumer contracts](https://eloisans.github.io/python-resource-engine/qa.html#consumer-contracts-pact))
- `GuardedTransport` and `guarded_client(policy)`, httpx within an `OutboundPolicy`: every address checked, redirects included, connections pinned to the checked address ([SSRF](https://eloisans.github.io/python-resource-engine/security.html#ssrf))
First release (0.1.0.dev0 is a development version, not on PyPI yet).

- REST and SOAP repositories, webhook publisher, audit exporter, OAuth2 client credentials
