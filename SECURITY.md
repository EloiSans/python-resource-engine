# Security

## Reporting a vulnerability

Please don't open a public issue. Report it privately through GitHub:
**Security → Report a vulnerability** on the repository
([private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)).

Include what you found, how to reproduce it, the package and version, and
the impact you expect. You will get an answer within a week. Once it's
fixed, we publish an advisory, crediting you unless you'd rather not be.

## What is supported

The latest minor release of each published package: today `0.1.x` of
`resource-engine`, `resource-engine-sqlalchemy`, `resource-engine-fastapi` and
`resource-engine-devtools`. Until 1.0, fixes go only into the latest minor
release; see [stability](docs/stability.md).

## What we treat as a vulnerability

Anything that lets a caller do or see more than the application's rules
allow: bypassing permissions, row or field rules, or tenancy through any
interface (REST, GraphQL, MCP, the explorer, consumers); SQL or template
injection; leaking secrets, tokens or hidden fields into responses, logs or
audit entries; forging events, tokens or webhooks the engine accepts.

The authorization conformance suite (`tests/conformance`) and the injection
tests pin many of these guarantees; a report usually becomes a new case there.
The last review, what it checked and what it fixed: [docs/security-review.md](docs/security-review.md).
