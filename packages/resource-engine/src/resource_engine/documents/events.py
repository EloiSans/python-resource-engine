"""Events recorded by document operations.

``resource``/``entity_id`` are the *owner's*, so the envelope key keeps all events
of an entity (its own and its documents') in order.
"""

from __future__ import annotations

from dataclasses import dataclass

from resource_engine.application.events import ResourceEvent


@dataclass(frozen=True, kw_only=True)
class DocumentEvent(ResourceEvent):
    """Base of the events about a record's documents."""

    document_id: str
    slot: str


@dataclass(frozen=True, kw_only=True)
class DocumentAttached(DocumentEvent):
    """Content is stored. ``processing`` tells the pipeline to pick it up."""

    content_type: str
    size: int | None
    processing: bool


@dataclass(frozen=True, kw_only=True)
class DocumentDetached(DocumentEvent):
    """A document was removed from a record."""

    pass


@dataclass(frozen=True, kw_only=True)
class DocumentProcessed(DocumentEvent):
    """A document passed every processor and can be downloaded."""

    pass


@dataclass(frozen=True, kw_only=True)
class DocumentRejected(DocumentEvent):
    """A processor refused a document; ``error`` says why."""

    error: str
