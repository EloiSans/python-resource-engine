"""Engine errors with stable codes.

Every error raised by the engine carries:

- ``code``: a stable identifier (``RE-Exxx``) that tools and agents can match on.
- ``message``: what went wrong.
- ``hint``: how to fix it.
- ``doc``: where to read more.

The catalogue lives in ``docs/errors.md``. Codes are never reused once published.
"""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic_core import to_jsonable_python

DOCS_BASE = "docs/errors.md"


def _jsonable(value: Any) -> Any:
    """``value`` ready for JSON on every transport: ids may be UUIDs, values
    dates or decimals. What JSON can't hold becomes its text; bytes that are
    not UTF-8, base64."""
    try:
        return to_jsonable_python(value, fallback=str)
    except UnicodeDecodeError:
        return to_jsonable_python(value, fallback=str, bytes_mode="base64")


class ResourceEngineError(Exception):
    """Base class for every error raised by the engine."""

    code: ClassVar[str] = "RE-E000"

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        doc: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.doc = doc or f"{DOCS_BASE}#{self.code.lower()}"
        self.details = details

    def __str__(self) -> str:
        parts = [f"{self.code}: {self.message}"]
        if self.hint:
            parts.append(self.hint)
        if self.doc:
            parts.append(f"See {self.doc}")
        return "\n".join(parts)

    @property
    def title(self) -> str:
        """A short sentence for people (not developers), in the current locale:
        what a user interface can show. ``message`` stays technical and English."""
        from resource_engine.i18n import pgettext

        return pgettext(self.code, TITLES.get(self.code, TITLES["RE-E000"]))

    def to_dict(self) -> dict[str, Any]:
        """The error as JSON-ready data: code, title, message, hint and details."""
        data: dict[str, Any] = {"code": self.code, "title": self.title, "message": self.message}
        if self.hint:
            data["hint"] = self.hint
        if self.doc:
            data["doc"] = self.doc
        if self.details is not None:
            data["details"] = _jsonable(self.details)
        return data


#: What each error means for a person using an application, in English; the
#: engine's catalogue (``resource_engine/locale``) translates them, keyed by code.
TITLES: dict[str, str] = {
    "RE-E000": "Something went wrong.",
    "RE-E001": "The application is misconfigured.",
    "RE-E002": "This kind of record does not exist.",
    "RE-E003": "This operation is not available.",
    "RE-E004": "The application is misconfigured.",
    "RE-E005": "The application is misconfigured.",
    "RE-E007": "The changes could not be saved together.",
    "RE-E008": "The application is misconfigured.",
    "RE-E009": "The history is not available.",
    "RE-E010": "A message template is missing.",
    "RE-E011": "A message template could not be filled in.",
    "RE-E012": "There are too many changes to save together.",
    "RE-E013": "This change can't be tried without saving it.",
    "RE-E014": "The request took too long. Try again later.",
    "RE-E101": "Some fields are not valid.",
    "RE-E102": "The record does not exist.",
    "RE-E103": "The search cannot be done this way.",
    "RE-E104": "The application is misconfigured.",
    "RE-E105": "Someone else changed this record. Reload it and try again.",
    "RE-E106": "Reload the record before changing it.",
    "RE-E107": "This request was already made with other data.",
    "RE-E108": "A related record does not exist.",
    "RE-E109": "Other records still depend on this one.",
    "RE-E110": "The request is too large.",
    "RE-E111": "The address is too long.",
    "RE-E112": "A record with these values already exists.",
    "RE-E201": "This step is not possible now.",
    "RE-E202": "This step does not exist.",
    "RE-E203": "These steps would repeat without end.",
    "RE-E204": "This message went round too many times.",
    "RE-E301": "This action does not exist.",
    "RE-E401": "Some messages could not be sent.",
    "RE-E402": "A message could not be handled.",
    "RE-E403": "The application is misconfigured.",
    "RE-E404": "The application is misconfigured.",
    "RE-E405": "A message could not be read.",
    "RE-E406": "A message was refused.",
    "RE-E501": "Another service did not answer. Try again later.",
    "RE-E502": "The email could not be delivered.",
    "RE-E601": "This kind of document does not exist.",
    "RE-E602": "This type of file is not accepted.",
    "RE-E603": "The file is too large.",
    "RE-E604": "The upload did not complete.",
    "RE-E605": "The document is not available yet.",
    "RE-E606": "A required document is missing.",
    "RE-E607": "Files cannot be stored right now. Try again later.",
    "RE-E608": "The file does not exist.",
    "RE-E609": "Files with this name are not accepted here.",
    "RE-E701": "Sign in to continue.",
    "RE-E702": "You are not allowed to do this.",
    "RE-E703": "The policy is not valid.",
    "RE-E704": "You cannot grant more than you have.",
    "RE-E705": "The policy uses a condition this system cannot apply.",
    "RE-E706": "You are not allowed to change some of these fields.",
    "RE-E707": "You cannot search or sort by this field.",
    "RE-E708": "Choose an organisation first.",
    "RE-E709": "This belongs to another organisation.",
    "RE-E710": "Too many requests. Wait a moment and try again.",
}


# --- Configuration (RE-E0xx): raised while building definitions, at bootstrap ---


class ConfigurationError(ResourceEngineError):
    """A resource, action or hook is declared incorrectly."""

    code = "RE-E001"


class ResourceNotRegistered(ResourceEngineError):
    """The resource isn't registered (RE-E002)."""

    code = "RE-E002"


class OperationNotEnabled(ResourceEngineError):
    """The operation isn't enabled on the resource (RE-E003)."""

    code = "RE-E003"


class StateFieldExposed(ConfigurationError):
    """The state field appears in a create/update schema."""

    code = "RE-E004"


class ExternalEffectInTransaction(ConfigurationError):
    """A hook marked as producing external effects is registered before commit."""

    code = "RE-E104"


# --- Input and lookup (RE-E1xx) ---


class VersioningNotSupported(ConfigurationError):
    """A versioned resource (``version_field``) uses a repository that cannot
    compare and set versions (``supports_versions``)."""

    code = "RE-E005"


class TransactionDoomed(ResourceEngineError):
    """An operation failed inside ``manager.transaction()``: the transaction can
    only roll back. ``details`` carries the original error's ``code`` and
    ``message``; the exception is chained to it."""

    code = "RE-E007"


class IdempotencyNotSupported(ConfigurationError):
    """An idempotency key was sent but the unit of work has no idempotency store."""

    code = "RE-E008"


class HistoryNotAvailable(ConfigurationError):
    """Transition history was asked for a resource without a state machine, or
    without an audit trail stored as a resource."""

    code = "RE-E009"


class ValidationFailed(ResourceEngineError):
    """The data doesn't match the operation's schema (RE-E101)."""

    code = "RE-E101"


class EntityNotFound(ResourceEngineError):
    """No record with that id, or none the caller may see (RE-E102)."""

    code = "RE-E102"


class InvalidQuery(ResourceEngineError):
    """A filter, sort field, search or page the resource doesn't allow (RE-E103)."""

    code = "RE-E103"


class QueryNotSupported(InvalidQuery):
    """The resource allows the query, but its store can't run it (a filter or
    sort without an index, a deep offset). ``details`` lists the ``filters``,
    ``order_by`` or ``offset`` refused and what the store supports."""


class TransactionTooLarge(ResourceEngineError):
    """One commit holds more writes than the store's transactions take
    (``max_writes``: 100 in DynamoDB and Cosmos DB, 500 in Firestore).
    ``details``: ``writes``, ``max_writes``."""

    code = "RE-E012"


class DryRunNotSupported(ResourceEngineError):
    """A dry run can't be rolled back here: the store writes at once
    (``transaction_scope`` ``"none"`` or ``"compensated"``: remote APIs), or
    the call is inside a real ``manager.transaction()`` (RE-E013).
    See docs/dry-runs.md."""

    code = "RE-E013"


class RequestTimedOut(ResourceEngineError):
    """The request ran past ``RequestLimits.timeout`` and was cancelled: its
    transaction rolled back (RE-E014, HTTP 504). ``details``: ``timeout``.
    See docs/security.md#request-and-resource-limits."""

    code = "RE-E014"


class RequestTooLarge(ResourceEngineError):
    """The request body is over ``RequestLimits.max_body_bytes`` (or
    ``max_upload_bytes`` on an upload route), counted as it arrives
    (RE-E110, HTTP 413). ``details``: ``max_bytes``."""

    code = "RE-E110"


class URLTooLong(ResourceEngineError):
    """The path and query string are over ``RequestLimits.max_url_bytes``
    (RE-E111, HTTP 414). ``details``: ``max_bytes``."""

    code = "RE-E111"


# --- State machines (RE-E2xx) ---


class VersionConflict(ResourceEngineError):
    """The record changed since the client read it (optimistic concurrency).

    ``details``: ``resource``, ``id``, ``expected`` (the version the write was
    based on) and ``current`` (when known). Reload the record and retry.
    """

    code = "RE-E105"


class VersionRequired(ResourceEngineError):
    """The resource requires the version the client read (``If-Match``)."""

    code = "RE-E106"


class IdempotencyKeyReused(ResourceEngineError):
    """The idempotency key was already used by the same caller for a different
    request (another operation, record or input)."""

    code = "RE-E107"


class ReferenceNotFound(ResourceEngineError):
    """A reference field points to a record that does not exist or that the
    caller may not read. ``details``: ``field``, ``resource``, ``id``."""

    code = "RE-E108"


class TemplateNotFound(ResourceEngineError):
    """No template with that name for the locale or any fallback.
    ``details``: ``name``, ``locale``, ``tried``."""

    code = "RE-E010"


class TemplateFailed(ResourceEngineError):
    """A template failed to render (a missing variable, a syntax error).
    ``details``: ``name`` and the renderer's ``error``."""

    code = "RE-E011"


class ReferenceInUse(ResourceEngineError):
    """The record cannot be deleted: other records reference it
    (``on_delete="restrict"``). ``details``: ``resource``, ``field``, ``id``."""

    code = "RE-E109"


class DuplicateRecord(ResourceEngineError):
    """The store refused the write: another record already has the values a
    unique constraint covers (a tax id, a code). The adapter that owns the
    constraint raises it (RE-E112, HTTP 409). ``details``: ``constraint``
    when the store names it."""

    code = "RE-E112"


class TransitionNotAllowed(ResourceEngineError):
    """The record's state doesn't allow the transition (RE-E201)."""

    code = "RE-E201"


class UnknownTransition(ResourceEngineError):
    """The state machine has no such transition (RE-E202)."""

    code = "RE-E202"


class TransitionLoop(ResourceEngineError):
    """Transitions set each other off: the same transition on the same record
    twice in one chain, or a chain longer than the manager's ``max_chain``
    (RE-E203). ``details.chain`` lists the steps; the operation rolls back."""

    code = "RE-E203"


class EventLoop(ResourceEngineError):
    """A message caused by a chain of more than ``max_depth`` events, each set
    off by the one before: likely handlers that trigger each other. It is
    dead-lettered rather than handled (RE-E204)."""

    code = "RE-E204"


# --- Actions (RE-E3xx) ---


class ActionNotFound(ResourceEngineError):
    """The resource has no such action (RE-E301)."""

    code = "RE-E301"


# --- Messaging (RE-E4xx) ---


class PublishFailed(ResourceEngineError):
    """Some messages could not be handed to the transport.

    ``failed_ids`` lists the envelope ids that were not accepted; the rest were.
    The outbox relay uses it to mark only the delivered messages as published.
    """

    code = "RE-E401"

    def __init__(self, message: str, *, failed_ids: list[str], **kw: object) -> None:
        super().__init__(message, details={"failed_ids": failed_ids}, **kw)  # type: ignore[arg-type]
        self.failed_ids = failed_ids


class NoHandler(ResourceEngineError):
    """An inbound message has a type no handler is registered for."""

    code = "RE-E402"


class OutboxNotSupported(ConfigurationError):
    """OutboxDelivery is used with a unit of work that has no outbox."""

    code = "RE-E403"


class InboxNotSupported(ConfigurationError):
    """A consumer was given an inbox unit of work factory whose units have no ``inbox()``."""

    code = "RE-E404"


class UndecodableMessage(ResourceEngineError):
    """An inbound message body is not an envelope or a CloudEvent."""

    code = "RE-E405"


class MessageRejected(ResourceEngineError):
    """Raise from a message handler to dead-letter the message without retrying it."""

    code = "RE-E406"


# --- External services (RE-E5xx) ---


class EmailRejected(ResourceEngineError):
    """The mail service refused a message for good (an invalid address, a
    blocked sender); retrying won't help. ``details``: ``recipients``,
    ``reason``."""

    code = "RE-E502"


class RemoteCallFailed(ResourceEngineError):
    """A call to an external service (REST, SOAP, OData...) failed.

    ``details`` carries ``service``, ``operation``, the upstream ``status`` (HTTP
    status, or ``None`` for transport errors and SOAP faults) and a short ``body``
    excerpt. HTTP adapters map it to 502 Bad Gateway.
    """

    code = "RE-E501"

    def __init__(
        self,
        message: str,
        *,
        service: str,
        operation: str,
        status: int | None = None,
        body: str | None = None,
        **kw: object,
    ) -> None:
        details = {"service": service, "operation": operation, "status": status}
        if body:
            details["body"] = body[:500]
        super().__init__(message, details=details, **kw)  # type: ignore[arg-type]
        self.service = service
        self.operation = operation
        self.status = status


# --- Documents and storage (RE-E6xx) ---


class DocumentSlotNotFound(ResourceEngineError):
    """The resource declares no document slot with that name."""

    code = "RE-E601"


class ContentTypeNotAllowed(ResourceEngineError):
    """The file's content type is not accepted by the slot."""

    code = "RE-E602"


class DocumentTooLarge(ResourceEngineError):
    """The file exceeds the slot's ``max_bytes``."""

    code = "RE-E603"


class UploadNotVerified(ResourceEngineError):
    """A presigned upload cannot be confirmed (missing object, too large, expired)."""

    code = "RE-E604"


class DocumentNotAvailable(ResourceEngineError):
    """The document exists but its content cannot be served in its current state."""

    code = "RE-E605"


class RequiredDocumentMissing(ResourceEngineError):
    """A transition needs a document the entity does not have yet."""

    code = "RE-E606"


class StorageFailed(ResourceEngineError):
    """The blob store failed (network, permissions, bucket missing)."""

    code = "RE-E607"


class BlobNotFound(ResourceEngineError):
    """No blob stored under the key."""

    code = "RE-E608"


class FileExtensionNotAllowed(ResourceEngineError):
    """The file's name doesn't end in one of the slot's ``extensions``."""

    code = "RE-E609"


# --- Identity (RE-E7xx) ---


class AuthenticationFailed(ResourceEngineError):
    """The caller's credentials are missing, malformed, expired or not trusted.

    ``details.reason`` is a short machine-readable reason (``missing``,
    ``expired``, ``invalid_signature``, ``invalid_audience``, ``invalid_issuer``,
    ``invalid_token``...). Messages never echo the token.
    """

    code = "RE-E701"

    def __init__(self, message: str, *, reason: str, **kw: object) -> None:
        super().__init__(message, details={"reason": reason}, **kw)  # type: ignore[arg-type]
        self.reason = reason


class PermissionDenied(ResourceEngineError):
    """The principal may not perform the action. ``details.action`` names it."""

    code = "RE-E702"


class InvalidPolicy(ResourceEngineError):
    """A policy does not validate against the catalogue; ``details.problems``
    lists ``{path, message}`` entries for the editor."""

    code = "RE-E703"


class PrivilegeEscalation(ResourceEngineError):
    """An editor tried to grant actions they do not hold themselves."""

    code = "RE-E704"


class ConditionNotSupported(ResourceEngineError):
    """A repository cannot apply a row-level filter; the operation fails closed."""

    code = "RE-E705"


class FieldNotWritable(ResourceEngineError):
    """The input sets fields the principal may not write; ``details.fields``
    lists them. Nothing is saved."""

    code = "RE-E706"


class FieldNotReadable(ResourceEngineError):
    """A query filters or sorts by fields the principal may not read;
    ``details.fields`` lists them."""

    code = "RE-E707"


class TenantRequired(ResourceEngineError):
    """A tenant-scoped resource needs a tenant: the caller has none, or a
    cross-tenant caller did not name one where it is required (create)."""

    code = "RE-E708"


class TenantMismatch(ResourceEngineError):
    """The operation names a tenant other than the caller's."""

    code = "RE-E709"


class RateLimited(ResourceEngineError):
    """Too many requests from this caller (or address) in the current window.
    ``details.retry_after`` says how many seconds to wait."""

    code = "RE-E710"


__all__ = [
    "TITLES",
    "ActionNotFound",
    "AuthenticationFailed",
    "BlobNotFound",
    "ConditionNotSupported",
    "ConfigurationError",
    "ContentTypeNotAllowed",
    "DocumentNotAvailable",
    "DocumentSlotNotFound",
    "DocumentTooLarge",
    "DryRunNotSupported",
    "DuplicateRecord",
    "EmailRejected",
    "EntityNotFound",
    "EventLoop",
    "ExternalEffectInTransaction",
    "FieldNotReadable",
    "FieldNotWritable",
    "FileExtensionNotAllowed",
    "HistoryNotAvailable",
    "IdempotencyKeyReused",
    "IdempotencyNotSupported",
    "InboxNotSupported",
    "InvalidPolicy",
    "InvalidQuery",
    "MessageRejected",
    "NoHandler",
    "OperationNotEnabled",
    "OutboxNotSupported",
    "PermissionDenied",
    "PrivilegeEscalation",
    "PublishFailed",
    "QueryNotSupported",
    "RateLimited",
    "ReferenceInUse",
    "ReferenceNotFound",
    "RemoteCallFailed",
    "RequestTimedOut",
    "RequestTooLarge",
    "RequiredDocumentMissing",
    "ResourceEngineError",
    "ResourceNotRegistered",
    "StateFieldExposed",
    "StorageFailed",
    "TemplateFailed",
    "TemplateNotFound",
    "TenantMismatch",
    "TenantRequired",
    "TransactionDoomed",
    "TransactionTooLarge",
    "TransitionLoop",
    "TransitionNotAllowed",
    "URLTooLong",
    "UndecodableMessage",
    "UnknownTransition",
    "UploadNotVerified",
    "ValidationFailed",
    "VersionConflict",
    "VersionRequired",
    "VersioningNotSupported",
]
