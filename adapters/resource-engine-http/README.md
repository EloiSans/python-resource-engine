# resource-engine-http

Generic HTTP integration for Resource Engine, for any HTTP API:

- `RestRepository`: resources stored in a JSON REST API (works out of the box with
  `resource-engine-fastapi` services).
- `SoapService` and `SoapRepository` (extra `soap`, uses zeep).
- `WebhookMessagePublisher`: events POSTed as envelope JSON or CloudEvents.
- `HttpAuditExporter`: audit entries POSTed to an HTTP endpoint.
- `OAuth2ClientCredentials`: outbound OAuth 2.0 for `httpx.AsyncClient`.

Adapters for one service have their own package, even over HTTP:
`resource-engine-trino`, `-postmark`, `-sendgrid`, `-gotenberg`, `-tika`,
BigQuery in `-gcp` and Microsoft Graph email in `-azure`.

Remote repositories are not transactional; read the notes in the
[adapter catalogue](https://github.com/EloiSans/python-resource-engine/blob/main/docs/adapters.md#remote-repositories-rest-soap).
Part of [Resource Engine](https://github.com/EloiSans/python-resource-engine#readme).
