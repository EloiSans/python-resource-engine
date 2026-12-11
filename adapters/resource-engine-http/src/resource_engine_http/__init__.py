"""Generic HTTP integration for Resource Engine: any HTTP API, not one vendor's.

- ``RestRepository`` / ``rest_unit_of_work_factory``: resources stored in a REST API.
- ``SoapService`` / ``SoapRepository``: SOAP services (extra ``soap``;
  import from ``resource_engine_http.soap``).
- ``WebhookMessagePublisher``: events POSTed to an HTTP endpoint.
- ``HttpAuditExporter``: audit entries POSTed to an HTTP endpoint.
- ``OAuth2ClientCredentials``: outbound OAuth 2.0 for any of the above.
- ``guarded_client`` / ``GuardedTransport``: outbound HTTP within an
  ``OutboundPolicy`` (SSRF protection).

Adapters for one service live in their own package, even over HTTP
(``resource-engine-trino``, ``-postmark``, ``-sendgrid``, ``-gotenberg``,
``-tika``, BigQuery in ``-gcp``, Microsoft Graph in ``-azure``). They use
``resource_engine_http.errors`` to report HTTP failures the same way.
"""

from resource_engine_http.audit import HttpAuditExporter
from resource_engine_http.auth import OAuth2ClientCredentials
from resource_engine_http.outbound import GuardedTransport, guarded_client
from resource_engine_http.rest import (
    RemoteUnitOfWork,
    RestEndpoint,
    RestRepository,
    default_list_params,
    default_parse_page,
    rest_unit_of_work_factory,
)
from resource_engine_http.webhook import WebhookMessagePublisher

__all__ = [
    "GuardedTransport",
    "HttpAuditExporter",
    "OAuth2ClientCredentials",
    "RemoteUnitOfWork",
    "RestEndpoint",
    "RestRepository",
    "WebhookMessagePublisher",
    "default_list_params",
    "default_parse_page",
    "guarded_client",
    "rest_unit_of_work_factory",
]
