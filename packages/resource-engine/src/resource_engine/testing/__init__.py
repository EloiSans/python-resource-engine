"""In-memory adapters for tests and prototypes."""

from typing import TYPE_CHECKING

from resource_engine.testing.activity import InMemoryActivityLog
from resource_engine.testing.email import RecordingEmailSender
from resource_engine.testing.engine import ConditionEngine
from resource_engine.testing.lifecycle import Lifecycle, sample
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

if TYPE_CHECKING:
    from resource_engine.testing.properties import (
        Properties,
        any_inputs,
        from_json_schema,
        valid_inputs,
    )

#: Names that need Hypothesis (the ``testing`` extra), imported on first use.
_PROPERTIES = ("Properties", "any_inputs", "from_json_schema", "valid_inputs")


def __getattr__(name: str) -> object:
    if name in _PROPERTIES:
        from resource_engine.testing import properties

        return getattr(properties, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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
    "Properties",
    "RecordedSpan",
    "RecordingEmailSender",
    "RecordingEventPublisher",
    "RecordingMessagePublisher",
    "RecordingTracer",
    "any_inputs",
    "application_operations",
    "from_json_schema",
    "sample",
    "valid_inputs",
]
