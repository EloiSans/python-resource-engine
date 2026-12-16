"""Resource Engine: declarative resources for business backends.

Import from here, or from the public modules docs/stability.md lists (the
first-level ones, such as ``resource_engine.messaging``). Deeper modules, and
``resource_engine.application``, are internal and can change in any release.
"""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _dist_version

from resource_engine.application.actions import Action
from resource_engine.application.chains import Then
from resource_engine.application.context import OperationContext
from resource_engine.application.events import (
    ActionExecuted,
    ResourceCreated,
    ResourceDeleted,
    ResourceEvent,
    ResourceUpdated,
    TransitionExecuted,
)
from resource_engine.application.hooks import HookPoint, external_effect, hook
from resource_engine.application.idempotency import IdempotencyJanitor
from resource_engine.application.manager import ResourceManager
from resource_engine.application.query import ListQuery, Page
from resource_engine.application.registry import ResourceRegistry
from resource_engine.application.relations import Link, Reference
from resource_engine.application.resource import (
    CRUD,
    CRUD_OPERATIONS,
    ActionDefinition,
    Resource,
    ResourceDefinition,
)
from resource_engine.application.settings import (
    Access,
    Audited,
    Cached,
    Internal,
    Listing,
    Subtype,
    Translatable,
    Versioned,
)
from resource_engine.application.slots import DocumentSlot
from resource_engine.application.state_machines import Machine, describe_machine
from resource_engine.application.timers import Timer, TimerJob
from resource_engine.application.transaction import DryRun
from resource_engine.application.views import Aggregate, Avg, Count, Max, Min, Sum
from resource_engine.domain import DomainError, DomainEvent
from resource_engine.errors import ResourceEngineError

try:
    __version__ = _dist_version("resource-engine")
except PackageNotFoundError:  # pragma: no cover - a source tree that was never installed
    __version__ = "0+unknown"

__all__ = [
    "CRUD",
    "CRUD_OPERATIONS",
    "Access",
    "Action",
    "ActionDefinition",
    "ActionExecuted",
    "Aggregate",
    "Audited",
    "Avg",
    "Cached",
    "Count",
    "DocumentSlot",
    "DomainError",
    "DomainEvent",
    "DryRun",
    "HookPoint",
    "IdempotencyJanitor",
    "Internal",
    "Link",
    "ListQuery",
    "Listing",
    "Machine",
    "Max",
    "Min",
    "OperationContext",
    "Page",
    "Reference",
    "Resource",
    "ResourceCreated",
    "ResourceDefinition",
    "ResourceDeleted",
    "ResourceEngineError",
    "ResourceEvent",
    "ResourceManager",
    "ResourceRegistry",
    "ResourceUpdated",
    "Subtype",
    "Sum",
    "Then",
    "Timer",
    "TimerJob",
    "TransitionExecuted",
    "Translatable",
    "Versioned",
    "describe_machine",
    "external_effect",
    "hook",
]
