"""Inbound side: route envelopes received from a broker to handlers."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from types import UnionType
from typing import Any, Protocol, TypeAliasType, _SpecialForm, overload

from pydantic import TypeAdapter, ValidationError

from resource_engine.domain.events import DomainEvent
from resource_engine.errors import ConfigurationError, MessageRejected, NoHandler
from resource_engine.messaging.envelope import EventEnvelope
from resource_engine.ports.messaging import MessageHandler

#: Payload types that aren't classes (``A | B``, ``Annotated[...]``, a ``type``
#: alias): type checkers can't tie the handler's parameter to them.
type _TypeForm = UnionType | TypeAliasType | _SpecialForm


class _OnEnvelope(Protocol):
    """``@router.on(...)`` over a handler of the envelope alone."""

    def __call__[R: Awaitable[None] | None](
        self, handler: Callable[[EventEnvelope], R], /
    ) -> Callable[[EventEnvelope], R]: ...


class _OnPayload[P](Protocol):
    """``@router.on(..., payload=P)`` over a handler of the envelope and a ``P``."""

    def __call__[R: Awaitable[None] | None](
        self, handler: Callable[[EventEnvelope, P], R], /
    ) -> Callable[[EventEnvelope, P], R]: ...


class EventRouter:
    """Dispatches envelopes by ``type``.

    Broker consumers (SQS poller, Service Bus receiver, Pub/Sub subscriber...) call
    ``dispatch`` and acknowledge the message only if it returns without error.
    Handlers typically call ``ResourceManager`` methods (an action, a transition).

    A handler registered with ``payload=`` (a Pydantic model, dataclass or any
    type Pydantic validates) gets the validated payload as a second argument:
    ``handler(envelope, payload)``. A payload that does not validate raises
    ``MessageRejected`` (RE-E406), so the message is dead-lettered without
    retries. The payload types also describe the consumed events in the
    AsyncAPI document. Type checkers verify that the handler takes that type,
    when it is a class; for other types (``A | B``, ``Annotated[...]``) its second
    parameter is ``Any``.

    Each type's description (AsyncAPI, the documentation site, the explorer)
    is ``register(..., description=...)``, else its handler's docstring, else
    the payload model's own (``description_of``).

    Args:
        ignore_unknown: Acknowledge types without a handler instead of
            raising ``NoHandler``.
        name: Consumer name used in the AsyncAPI document (its channel).
        description: What this consumer does, for the AsyncAPI document.
    """

    def __init__(
        self,
        *,
        ignore_unknown: bool = False,
        name: str | None = None,
        description: str | None = None,
    ) -> None:
        self._handlers: dict[str, list[tuple[MessageHandler, bool]]] = {}
        #: Event type → the payload version its handlers are written for.
        self._versions: dict[str, str] = {}
        self._payloads: dict[str, Any] = {}
        self._adapters: dict[str, TypeAdapter[Any]] = {}
        self._descriptions: dict[str, str] = {}
        self.ignore_unknown = ignore_unknown
        self.name = name
        self.description = description

    @overload
    def register[P, R: Awaitable[None] | None](
        self,
        event_type: str | type[DomainEvent],
        handler: Callable[[EventEnvelope, P], R],
        *,
        payload: type[P],
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> Callable[[EventEnvelope, P], R]: ...
    @overload
    def register[R: Awaitable[None] | None](
        self,
        event_type: str | type[DomainEvent],
        handler: Callable[[EventEnvelope], R],
        *,
        payload: None = None,
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> Callable[[EventEnvelope], R]: ...
    @overload
    def register[R: Awaitable[None] | None](
        self,
        event_type: str | type[DomainEvent],
        handler: Callable[[EventEnvelope, Any], R],
        *,
        payload: _TypeForm,
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> Callable[[EventEnvelope, Any], R]: ...
    def register(
        self,
        event_type: str | type[DomainEvent],
        handler: Callable[..., Any],
        *,
        payload: Any = None,
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> Callable[..., Any]:
        """``schema_version``: the payload version the handler is written for;
        other versions of the type (published side by side) are acknowledged
        without calling it. ``None``: every version.

        ``description``: what this type is, for the documentation and the
        explorer (default: the handler's docstring, then the payload model's)."""
        name = event_type if isinstance(event_type, str) else event_type.__name__
        if description is not None:
            known_text = self._descriptions.get(name)
            if known_text is not None and known_text != description:
                raise ConfigurationError(
                    f"Event type {name!r} is registered with two descriptions",
                    hint="Describe the type once, in one of its register() calls.",
                    doc="docs/messaging.md#typed-payloads",
                )
        if schema_version is not None:
            known_version = self._versions.get(name)
            if known_version is not None and known_version != str(schema_version):
                raise ConfigurationError(
                    f"Event type {name!r} is registered for two schema versions",
                    hint="Handle one version of an event per router.",
                    doc="docs/versioning.md#events",
                )
            self._versions[name] = str(schema_version)
        if payload is not None:
            known = self._payloads.get(name)
            if known is not None and known is not payload:
                raise ConfigurationError(
                    f"Event type {name!r} is registered with two payload types",
                    hint="Use one payload model per event type.",
                    doc="docs/messaging.md#typed-payloads",
                )
            self._payloads[name] = payload
            self._adapters[name] = TypeAdapter(payload)
        if description is not None:
            self._descriptions[name] = description
        self._handlers.setdefault(name, []).append((handler, payload is not None))
        return handler

    def include(self, other: EventRouter) -> EventRouter:
        """Add ``other``'s handlers (and payload types) to this router, so one
        consumer or one outbox feed serves both: ``processes.include(mailer.router())``.
        Returns ``self``."""
        for event_type, handlers in other._handlers.items():
            for handler, typed in handlers:
                payload = other._payloads.get(event_type) if typed else None
                self.register(
                    event_type,
                    handler,
                    payload=payload,
                    schema_version=other._versions.get(event_type),
                    description=other._descriptions.get(event_type),
                )
        return self

    @overload
    def on[P](
        self,
        event_type: str | type[DomainEvent],
        *,
        payload: type[P],
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> _OnPayload[P]: ...
    @overload
    def on(
        self,
        event_type: str | type[DomainEvent],
        *,
        payload: None = None,
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> _OnEnvelope: ...
    @overload
    def on(
        self,
        event_type: str | type[DomainEvent],
        *,
        payload: _TypeForm | type[Any],  # ``A | B`` is seen as both
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> _OnPayload[Any]: ...
    def on(
        self,
        event_type: str | type[DomainEvent],
        *,
        payload: Any = None,
        schema_version: int | str | None = None,
        description: str | None = None,
    ) -> Any:
        """Decorator form of ``register``."""
        return lambda handler: self.register(
            event_type,
            handler,
            payload=payload,
            schema_version=schema_version,
            description=description,
        )

    def schema_version(self, event_type: str) -> str | None:
        """The payload version handled for ``event_type`` (``None``: any)."""
        return self._versions.get(event_type)

    @property
    def event_types(self) -> list[str]:
        """The event types with a handler."""
        return list(self._handlers)

    def payload_type(self, event_type: str) -> Any:
        """The payload type registered for ``event_type``, or ``None``."""
        return self._payloads.get(event_type)

    def description_of(self, event_type: str) -> str | None:
        """What ``event_type`` is: the ``description`` given to ``register``,
        else the first handler docstring, else the payload model's own
        docstring (a parametrized generic, ``Envelope[Order]``, has its
        generic's; pydantic's and other libraries' base classes never count)."""
        explicit = self._descriptions.get(event_type)
        if explicit:
            return explicit
        for handler in self.handlers(event_type):
            doc = _callable_doc(handler)
            if doc:
                return doc
        return type_doc(self._payloads.get(event_type))

    def handlers(self, event_type: str) -> list[MessageHandler]:
        """The handlers of ``event_type``, in registration order."""
        return [h for h, _ in self._handlers.get(event_type, ())]

    def parse(self, envelope: EventEnvelope) -> Any:
        """The envelope's payload validated against its registered type."""
        adapter = self._adapters.get(envelope.type)
        if adapter is None:
            return envelope.payload
        try:
            return adapter.validate_python(dict(envelope.payload))
        except ValidationError as exc:
            raise MessageRejected(
                f"Invalid payload for {envelope.type!r}",
                hint="The producer sent a payload that does not match the consumer's "
                "model; fix the producer or the model, then replay the dead letter.",
                details=exc.errors(include_url=False, include_context=False),
            ) from exc

    async def dispatch(self, envelope: EventEnvelope) -> None:
        """Run the handlers of the envelope's type. Unknown types raise, unless
        ``ignore_unknown``."""
        handlers = self._handlers.get(envelope.type)
        if not handlers:
            if self.ignore_unknown:
                return
            raise NoHandler(
                f"No handler registered for event type {envelope.type!r}",
                hint=f"Registered types: {', '.join(self._handlers) or '(none)'}",
            )
        wanted = self._versions.get(envelope.type)
        if wanted is not None and envelope.schema_version != wanted:
            return  # another version of the event, published for other consumers
        payload = self.parse(envelope) if envelope.type in self._adapters else None
        for handler, typed in handlers:
            result = handler(envelope, payload) if typed else handler(envelope)  # type: ignore[call-arg]
            if inspect.isawaitable(result):
                await result


#: Modules whose classes' docstrings describe the library, not the event.
_LIBRARY_MODULES = (
    "abc",
    "builtins",
    "collections",
    "dataclasses",
    "enum",
    "functools",
    "pydantic",
    "typing",
    "unittest",
)


def _library(cls: type) -> bool:
    module = getattr(cls, "__module__", "") or ""
    return module.split(".", 1)[0] in _LIBRARY_MODULES


def type_doc(payload: Any) -> str | None:
    """A payload type's own docstring, or the nearest one of the
    application's base classes; ``None`` for no type, for library classes
    (pydantic's ``BaseModel`` text) and for the signature ``@dataclass``
    writes when there is none."""
    if not isinstance(payload, type):
        return None
    for cls in payload.__mro__:
        if _library(cls):
            return None
        doc = cls.__dict__.get("__doc__")
        if doc and not doc.startswith(f"{cls.__name__}("):
            return inspect.cleandoc(doc)
    return None


def _callable_doc(handler: Any) -> str | None:
    """A handler's own docstring: a function's or a method's; for a callable
    object, its class's (``functools.partial`` and other library callables
    don't count)."""
    if inspect.isfunction(handler) or inspect.ismethod(handler):
        doc = getattr(handler, "__doc__", None)
        return inspect.cleandoc(doc) if doc else None
    return type_doc(type(handler))


def handler_name(handler: Any) -> str:
    """``module.qualname`` of a handler (a ``functools.partial``'s function),
    for the documentation and the explorer."""
    target = getattr(handler, "func", handler)
    module = getattr(target, "__module__", None) or ""
    name = getattr(target, "__qualname__", None) or type(target).__qualname__
    return f"{module}.{name}" if module else name
