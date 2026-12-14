"""FastAPI adapter for Resource Engine."""

from resource_engine_fastapi.access import AccessLogMiddleware, install_access_log
from resource_engine_fastapi.asyncapi import mount_asyncapi
from resource_engine_fastapi.auth import (
    bearer_actor,
    bearer_token,
    forwarded_client_certificate,
    request_credentials,
)
from resource_engine_fastapi.docs import mount_docs
from resource_engine_fastapi.email_events import mount_email_events
from resource_engine_fastapi.errors import (
    install_exception_handlers,
    request_validation_details,
    status_for,
)
from resource_engine_fastapi.events import build_event_receiver, default_decoder
from resource_engine_fastapi.explorer import mount_explorer
from resource_engine_fastapi.i18n import LocaleMiddleware, install_locale
from resource_engine_fastapi.router import build_resource_router, build_router, mount_resources
from resource_engine_fastapi.security import SecurityMiddleware, install_security

__all__ = [
    "AccessLogMiddleware",
    "LocaleMiddleware",
    "SecurityMiddleware",
    "bearer_actor",
    "bearer_token",
    "build_event_receiver",
    "build_resource_router",
    "build_router",
    "default_decoder",
    "forwarded_client_certificate",
    "install_access_log",
    "install_exception_handlers",
    "install_locale",
    "install_security",
    "mount_asyncapi",
    "mount_docs",
    "mount_email_events",
    "mount_explorer",
    "mount_resources",
    "request_credentials",
    "request_validation_details",
    "status_for",
]
