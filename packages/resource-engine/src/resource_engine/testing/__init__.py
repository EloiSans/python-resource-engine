"""In-memory adapters for tests and prototypes."""

from resource_engine.testing.activity import InMemoryActivityLog
from resource_engine.testing.email import RecordingEmailSender
from resource_engine.testing.engine import ConditionEngine
from resource_engine.testing.lifecycle import Lifecycle
from resource_engine.testing.memory import (
    InMemoryInbox,
    InMemoryLocks,
    InMemoryQueue,
    InMemoryRepository,
    InMemoryStore,
    InMemoryUnitOfWork,
    RecordingEventPublisher,
    RecordingMessagePublisher,
)
from resource_engine.testing.permissions import PermissionMatrix, application_operations
from resource_engine.testing.search import InMemorySearch
from resource_engine.testing.storage import InMemoryBlobStore
from resource_engine.testing.tracing import RecordedSpan, RecordingTracer

__all__ = [
    "ConditionEngine",
    "InMemoryActivityLog",
    "InMemoryBlobStore",
    "InMemoryInbox",
    "InMemoryLocks",
    "InMemoryQueue",
    "InMemoryRepository",
    "InMemorySearch",
    "InMemoryStore",
    "InMemoryUnitOfWork",
    "Lifecycle",
    "PermissionMatrix",
    "RecordedSpan",
    "RecordingEmailSender",
    "RecordingEventPublisher",
    "RecordingMessagePublisher",
    "RecordingTracer",
    "application_operations",
]
