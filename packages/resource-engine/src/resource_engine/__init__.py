"""Resource Engine: declarative resources for business backends.

Public API. Import from here rather than from submodules; submodule layout may
change before 1.0.
"""

from resource_engine.application.actions import Action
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
from resource_engine.application.views import Aggregate, Avg, Count, Max, Min, Sum
from resource_engine.domain import DomainError, DomainEvent
from resource_engine.errors import ResourceEngineError

__version__ = "0.1.0.dev0"

__all__ = [
    "Aggregate",
    "Avg",
    "Count",
    "Max",
    "Min",
    "Sum",
    "CRUD",
    "CRUD_OPERATIONS",
    "Access",
    "Action",
    "ActionDefinition",
    "ActionExecuted",
    "Audited",
    "Cached",
    "DocumentSlot",
    "DomainError",
    "DomainEvent",
    "HookPoint",
    "IdempotencyJanitor",
    "Internal",
    "Link",
    "ListQuery",
    "Listing",
    "Machine",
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
    "Timer",
    "TimerJob",
    "TransitionExecuted",
    "Translatable",
    "Versioned",
    "describe_machine",
    "external_effect",
    "hook",
]
