"""What policies can talk about: actions and attributes, derived from the registry.

Published to front ends (``GET /authz/catalog``) to build policy editors.
"""

from __future__ import annotations

import enum
import types
import typing
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from resource_engine.authz.conditions import MAX_RELATED_DEPTH, OPERATORS

if typing.TYPE_CHECKING:
    from resource_engine.application.registry import ResourceRegistry
    from resource_engine.application.resource import ResourceDefinition


@dataclass(frozen=True)
class AttributeInfo:
    """An attribute policies can test: its path (``resource.amount``), type and allowed values."""

    path: str
    type: str
    enum: list[Any] | None = None
    description: str | None = None


@dataclass(frozen=True)
class ActionInfo:
    """An action policies can grant, with the input attributes it takes."""

    name: str
    resource: str
    kind: str  # crud, transition, action, attach, detach, download, read, write
    qualifier: str | None = None
    description: str | None = None
    wildcards: bool = True  # False: only explicit grants match (sensitive resources)
    input: list[AttributeInfo] = field(default_factory=list)
    restricted: bool = False  # field actions: restricted in code (needs a grant)
    #: Only a grant naming this action exactly matches: no wildcard, not even
    #: for roles that include sensitive actions (publishing events by hand).
    exact: bool = False


FIELD_KINDS = ("read", "write")


SUBJECT_ATTRIBUTES = [
    AttributeInfo("subject.id", "string", description="provider:subject"),
    AttributeInfo("subject.subject", "string"),
    AttributeInfo("subject.provider", "string"),
    AttributeInfo("subject.roles", "list", description="Application roles"),
    AttributeInfo("subject.groups", "list"),
    AttributeInfo("subject.scopes", "list"),
    AttributeInfo("subject.tenant", "string"),
    AttributeInfo("subject.client_id", "string"),
    AttributeInfo("subject.service", "boolean"),
    AttributeInfo("subject.email", "string"),
]
CONTEXT_ATTRIBUTES = [
    AttributeInfo("context.operation", "string"),
    AttributeInfo("context.action", "string"),
    AttributeInfo("context.now", "datetime"),
]


def _type_of(annotation: Any) -> tuple[str, list[Any] | None]:
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        return _type_of(typing.get_args(annotation)[0])
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        return _type_of(args[0]) if len(args) == 1 else ("any", None)
    if origin is typing.Literal:
        return "string", list(typing.get_args(annotation))
    if origin in (list, set, frozenset, tuple):
        return "list", None
    if origin in (dict, Mapping):
        return "object", None
    if isinstance(annotation, type):
        if issubclass(annotation, bool):
            return "boolean", None
        if issubclass(annotation, enum.Enum):
            return "string", [m.value for m in annotation]
        if issubclass(annotation, int | float | Decimal):
            return "number", None
        if issubclass(annotation, datetime):
            return "datetime", None
        if issubclass(annotation, date):
            return "date", None
        if issubclass(annotation, str):
            return "string", None
        if issubclass(annotation, BaseModel | dict):
            return "object", None
    return "any", None


def schema_attributes(prefix: str, schema: type[BaseModel] | None) -> list[AttributeInfo]:
    """The attributes of a Pydantic schema, under ``prefix``."""
    if schema is None:
        return []
    out = []
    for name, f in schema.model_fields.items():
        kind, values = _type_of(f.annotation)
        out.append(AttributeInfo(f"{prefix}.{name}", kind, values, f.description))
    return out


@dataclass
class Catalog:
    """Every action and attribute of an application, for policy editors and validation."""

    actions: dict[str, ActionInfo]
    resource_attributes: dict[str, list[AttributeInfo]]
    #: The owner field of each resource that has one (``Access(owner_field=)``).
    owner_fields: dict[str, str] = field(default_factory=dict)
    #: The registered resources: what ``related`` conditions can read.
    registered: frozenset[str] = frozenset()
    #: The tenant field of each tenant-scoped resource.
    tenant_fields: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_registry(cls, registry: ResourceRegistry) -> Catalog:
        """The catalogue of a registry's resources and engine actions."""
        actions: dict[str, ActionInfo] = {}
        attributes: dict[str, list[AttributeInfo]] = {}
        owners: dict[str, str] = {}
        tenants: dict[str, str] = {}
        for d in registry:
            attributes[d.name] = cls._resource_attributes(d)
            if d.owner_field:
                owners[d.name] = d.owner_field
            if d.tenant_field:
                tenants[d.name] = d.tenant_field
            for action in cls._actions(d):
                actions[action.name] = action
        registered = frozenset(attributes)
        for action in registry.engine_actions():
            attributes.setdefault(action.resource, [])
            actions[action.name] = action
        return cls(actions, attributes, owners, registered, tenants)

    @staticmethod
    def _resource_attributes(d: ResourceDefinition) -> list[AttributeInfo]:
        attrs = schema_attributes("resource", d.schemas.get("read"))
        for machine in d.machines.values():
            path = f"resource.{machine.state_field}"
            states = [s.id for s in machine.info.states]
            label = "State" if len(d.machines) == 1 else f"State ({machine.name})"
            attrs = [a for a in attrs if a.path != path]
            attrs.append(AttributeInfo(path, "string", states, label))
        return attrs

    @staticmethod
    def _actions(d: ResourceDefinition) -> Iterable[ActionInfo]:
        wild = d.authz_wildcards
        for op in d.operations:
            schema = d.schemas.get(op) if op in ("create", "update") else None
            yield ActionInfo(
                f"{d.name}:{op}",
                d.name,
                "crud",
                description=d.operation_docs.get(op),
                wildcards=wild,
                input=schema_attributes("input", schema),
            )
        if d.machine is not None:
            for event in d.transitions:
                yield ActionInfo(
                    f"{d.name}:transition:{event}",
                    d.name,
                    "transition",
                    event,
                    wildcards=wild,
                    input=schema_attributes("input", d.transition_schemas.get(event)),
                )
        for a in d.actions.values():
            yield ActionInfo(
                f"{d.name}:action:{a.name}",
                d.name,
                "action",
                a.name,
                description=(a.description or "").split("\n", 1)[0] or None,
                wildcards=wild,
                input=schema_attributes("input", a.input_schema),
            )
        for slot in d.document_slots.values():
            for kind in ("attach", "detach", "download"):
                yield ActionInfo(
                    f"{d.name}:{kind}:{slot.name}",
                    d.name,
                    kind,
                    slot.name,
                    description=slot.description,
                    wildcards=wild,
                )
        restricted = set(d.restricted_fields)
        for kind, names in (("read", _read_fields(d)), ("write", _write_fields(d))):
            for name, description in names.items():
                yield ActionInfo(
                    f"{d.name}:{kind}:{name}",
                    d.name,
                    kind,
                    name,
                    description=description,
                    wildcards=wild,
                    # everyone may read the owner; only an explicit grant writes it
                    restricted=name in restricted or (kind == "write" and name == d.owner_field),
                )

    # ------------------------------------------------------------- queries

    def field_actions(self, resource: str, kind: str) -> dict[str, ActionInfo]:
        """Field actions of ``resource`` (``kind`` ``read`` or ``write``), by field."""
        return {
            a.qualifier: a
            for a in self.actions.values()
            if a.resource == resource and a.kind == kind and a.qualifier
        }

    def matching(self, pattern: str, *, include_sensitive: bool = False) -> list[str]:
        """The actions ``pattern`` grants (wildcards allowed); sensitive ones only when
        ``include_sensitive``."""
        return [
            name
            for name, info in self.actions.items()
            if action_matches(
                pattern, name, wildcards=info.wildcards or include_sensitive, exact=info.exact
            )
        ]

    def attribute_types(self, actions: Iterable[str]) -> dict[str, str]:
        """Attributes a condition may use for all of ``actions`` (intersection of
        resource and input attributes; subject and context always)."""
        common: dict[str, str] | None = None
        for name in actions:
            info = self.actions[name]
            attrs = {
                a.path: a.type for a in [*self.resource_attributes[info.resource], *info.input]
            }
            common = attrs if common is None else {k: v for k, v in common.items() if k in attrs}
        out = {a.path: a.type for a in [*SUBJECT_ATTRIBUTES, *CONTEXT_ATTRIBUTES]}
        out.update(common or {})
        return out

    def related_types(self, resource: str) -> dict[str, str] | None:
        """The fields a ``related`` condition can read on ``resource`` (``{field:
        type}``, its read schema), or ``None`` when it is not registered."""
        if resource not in self.registered:
            return None
        return {a.path.split(".", 1)[1]: a.type for a in self.resource_attributes.get(resource, [])}

    def related(self) -> dict[str, Any]:
        """What ``related`` conditions can read: each registered resource's fields
        (for ``on`` and ``related.*``), its tenant field, and how deep they nest."""
        return {
            "max_depth": MAX_RELATED_DEPTH,
            "resources": {
                name: {
                    "fields": [
                        {**asdict(a), "path": "related." + a.path.split(".", 1)[1]}
                        for a in self.resource_attributes.get(name, [])
                    ],
                    "tenant_field": self.tenant_fields.get(name),
                }
                for name in sorted(self.registered)
            },
        }

    def to_dict(self) -> dict[str, Any]:
        """The catalogue as JSON-ready data (``/authz/catalog``)."""
        return {
            "operators": list(OPERATORS),
            "subject": [asdict(a) for a in SUBJECT_ATTRIBUTES],
            "context": [asdict(a) for a in CONTEXT_ATTRIBUTES],
            "related": self.related(),
            "resources": {
                name: {
                    "attributes": [asdict(a) for a in attrs],
                    "actions": [asdict(a) for a in self.actions.values() if a.resource == name],
                    "owner": self.owner(name),
                }
                for name, attrs in self.resource_attributes.items()
            },
        }

    def owner(self, resource: str) -> dict[str, Any] | None:
        """``resource``'s owner field and the condition "only their own records",
        for an editor's switch; ``None`` when records have no owner."""
        name = self.owner_fields.get(resource)
        if name is None:
            return None
        return {"field": name, "condition": own_condition(name)}


def own_condition(owner_field: str) -> dict[str, Any]:
    """The condition "the record's owner is the caller"."""
    return {"eq": [{"attr": f"resource.{owner_field}"}, {"attr": "subject.id"}]}


def _read_fields(d: ResourceDefinition) -> dict[str, str | None]:
    schema = d.schemas.get("read")
    if schema is None:
        return {}
    return {n: f.description for n, f in schema.model_fields.items() if n != d.id_field}


def _write_fields(d: ResourceDefinition) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for role in ("create", "update"):
        schema = d.schemas.get(role) if d.enabled(role) else None
        for n, f in (schema.model_fields if schema else {}).items():
            if n != d.id_field:
                out.setdefault(n, f.description)
    return out


def action_matches(
    pattern: str, action: str, *, wildcards: bool = True, exact: bool = False
) -> bool:
    """``*`` matches one segment; a trailing ``*`` matches the rest.

    With ``wildcards=False`` (sensitive resources) the resource segment must be
    named explicitly; with ``exact`` only the action itself matches.
    """
    if exact:
        return pattern == action
    p, a = pattern.split(":"), action.split(":")
    if not wildcards and p[0] != a[0]:
        return False
    for i, part in enumerate(p):
        if part == "*" and i == len(p) - 1:
            return len(a) >= len(p)
        if i >= len(a) or (part != "*" and part != a[i]):
            return False
    return len(a) == len(p)
