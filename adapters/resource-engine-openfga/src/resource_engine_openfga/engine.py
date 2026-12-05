"""``OpenFgaEngine``: relationship checks against an OpenFGA store."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, override

from openfga_sdk.client import ClientConfiguration, OpenFgaClient
from openfga_sdk.client.models import ClientCheckRequest, ClientListObjectsRequest, ClientTuple
from resource_engine.authz.catalog import action_matches
from resource_engine.errors import ConditionNotSupported, RemoteCallFailed
from resource_engine.ports.authz import AuthzRequest, PolicyEngine

if TYPE_CHECKING:
    from resource_engine.application.registry import ResourceRegistry


def _cel_value(value: Any) -> Any:
    """A value OpenFGA's CEL conditions can take, or ``None``."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, Decimal | float):
        return float(value)
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=UTC)
        return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat() + "T00:00:00Z"
    if isinstance(value, list | tuple | set | frozenset):
        items = [_cel_value(v) for v in value]
        return [i for i in items if i is not None]
    return None


def safe_id(value: Any) -> str:
    """OpenFGA ids cannot contain ``:``, ``#`` or spaces (``Principal.id`` is
    ``provider:subject``): ``:`` becomes ``|``, ``#`` ``~`` and spaces ``_``."""
    return str(value).replace(":", "|").replace("#", "~").replace(" ", "_")


class OpenFgaEngine(PolicyEngine):
    """``PolicyEngine`` over OpenFGA (relationship-based access control).

    Args:
        client: An ``OpenFgaClient`` bound to a store (and model), or pass
            ``api_url``/``store_id``/``model_id`` to build one.
        relations: Action pattern → relation, e.g. ``{"invoices:get": "viewer",
            "invoices:create": "creator", "invoices:read:notes": "auditor"}``.
            The first matching pattern wins; unmapped actions are denied.
        user_type: Type of principals (``user:<Principal.id>``).
        role_type: Type of application roles. The caller's roles are sent as
            contextual tuples ``user:<id> member role:<name>``, so models can grant
            through ``role#member`` without syncing role assignments. ``None``
            disables it.
        object_types: Resource name → OpenFGA type (default: the resource name).
        collection_id: Object standing for the whole collection, used by actions
            that have no record (``<type>:collection``).
        collection_actions: Patterns of actions checked on the collection object
            (default: ``*:create``).
        max_objects: Row filters list at most this many objects; beyond it the
            filter is refused (``ConditionNotSupported``) rather than truncated.
        conditions: The model has conditions (CEL) on its tuples. Every check
            then sends the condition context: the operation's input as
            ``input_<field>``, the record as ``resource_<field>``, plus
            ``action``, ``operation`` and ``now`` (RFC 3339). Decisions that
            need the input wait for it: at step 2 the engine answers "decide
            with the record", and the check runs at step 5b with both.
    """

    def __init__(
        self,
        client: OpenFgaClient | None = None,
        *,
        relations: Mapping[str, str],
        api_url: str | None = None,
        store_id: str | None = None,
        model_id: str | None = None,
        user_type: str = "user",
        role_type: str | None = "role",
        object_types: Mapping[str, str] | None = None,
        collection_id: str = "collection",
        collection_actions: Iterable[str] = ("*:create",),
        max_objects: int = 1000,
        conditions: bool = False,
    ) -> None:
        if client is None:
            client = OpenFgaClient(
                ClientConfiguration(
                    api_url=api_url, store_id=store_id, authorization_model_id=model_id
                )
            )
        self.client = client
        self.relations = dict(relations)
        self.user_type = user_type
        self.role_type = role_type
        self.object_types = dict(object_types or {})
        self.collection_id = collection_id
        self.collection_actions = tuple(collection_actions)
        self.max_objects = max_objects
        self.conditions = conditions
        self._id_types: dict[str, type[Any]] = {}

    def bind(self, registry: ResourceRegistry) -> None:
        """Called by ``EngineAuthorizer``: learn each resource's id type."""
        self._id_types = {d.name: d.id_type for d in registry}

    # ------------------------------------------------------------------ naming

    def relation(self, action: str) -> str | None:
        """The relation that grants ``action``, if any."""
        return next((r for p, r in self.relations.items() if action_matches(p, action)), None)

    def object_type(self, resource: str) -> str:
        """The OpenFGA type of ``resource``: configured, or its name."""
        return self.object_types.get(resource, resource)

    def object(self, resource: str, entity_id: Any) -> str:
        """The OpenFGA object of a record, as ``type:id``."""
        return f"{self.object_type(resource)}:{safe_id(entity_id)}"

    def user_ref(self, principal_id: str) -> str:
        """The OpenFGA user for a ``Principal.id`` (``oidc:ann`` → ``user:oidc|ann``):
        use it in ``TupleSync`` relations and when writing tuples yourself."""
        return f"{self.user_type}:{safe_id(principal_id)}"

    def user(self, subject: Mapping[str, Any]) -> str:
        """The OpenFGA user of ``subject``."""
        return self.user_ref(subject["id"])

    def _context_tuples(self, subject: Mapping[str, Any]) -> list[ClientTuple]:
        if self.role_type is None:
            return []
        user = self.user(subject)
        return [
            ClientTuple(user=user, relation="member", object=f"{self.role_type}:{role}")
            for role in subject.get("roles") or ()
        ]

    # ---------------------------------------------------------------- decisions

    @override
    async def evaluate(self, request: AuthzRequest) -> Any:
        relation = self.relation(request.action)
        if request.subject is None or relation is None or request.resource_type is None:
            return False
        user = self.user(request.subject)
        tuples = self._context_tuples(request.subject) or None
        key = {"attr": f"resource.{request.id_field}"}
        context = self.condition_context(request) if self.conditions else None
        if self.conditions and request.input is ... and not request.filter:
            return {"exists": key}  # conditions may read the input: decide at step 5b
        if any(action_matches(p, request.action) for p in self.collection_actions):
            if self.conditions and request.resource is ... and request.input is ...:
                return {"exists": key}
            target = self.object(request.resource_type, self.collection_id)
            return await self._check(user, relation, target, tuples, context)
        if request.resource is not ...:
            target = self.object(request.resource_type, request.entity_id)
            return await self._check(user, relation, target, tuples, context)
        if not request.filter:  # decided on the record (step 5b)
            return {"exists": key}
        ids = await self._list(user, relation, request.resource_type, tuples, context)
        return {"in": [key, ids]}

    def condition_context(self, request: AuthzRequest) -> dict[str, Any]:
        """The CEL parameters a conditional tuple can declare: ``input_<field>``,
        ``resource_<field>``, ``action``, ``operation`` and ``now``. Values are
        scalars (decimals as doubles, dates as RFC 3339 text) or lists of them;
        nested objects and ``None`` are left out."""
        context: dict[str, Any] = {}
        for prefix, values in (("input", request.input), ("resource", request.resource)):
            if isinstance(values, Mapping):
                for name, value in values.items():
                    converted = _cel_value(value)
                    if converted is not None:
                        context[f"{prefix}_{name}"] = converted
        for name in ("action", "operation", "now"):
            converted = _cel_value(request.context.get(name))
            if converted is not None:
                context[name] = converted
        return context

    async def _check(
        self,
        user: str,
        relation: str,
        target: str,
        tuples: list[ClientTuple] | None,
        context: dict[str, Any] | None = None,
    ) -> bool:
        try:
            response = await self.client.check(
                ClientCheckRequest(
                    user=user,
                    relation=relation,
                    object=target,
                    contextual_tuples=tuples,
                    context=context or None,
                )
            )
        except Exception as exc:  # the SDK raises its own exception hierarchy
            raise RemoteCallFailed(
                f"OpenFGA check failed: {exc}", service="openfga", operation="check"
            ) from exc
        return bool(response.allowed)

    async def _list(
        self,
        user: str,
        relation: str,
        resource: str,
        tuples: list[ClientTuple] | None,
        context: dict[str, Any] | None = None,
    ) -> list[Any]:
        kind = self.object_type(resource)
        try:
            response = await self.client.list_objects(
                ClientListObjectsRequest(
                    user=user,
                    relation=relation,
                    type=kind,
                    contextual_tuples=tuples,
                    context=context or None,
                )
            )
        except Exception as exc:
            raise RemoteCallFailed(
                f"OpenFGA list_objects failed: {exc}", service="openfga", operation="list_objects"
            ) from exc
        parse = self._id_types.get(resource, str)
        ids = []
        for name in response.objects or ():
            raw = name.partition(":")[2].replace("|", ":")
            if raw == self.collection_id:
                continue
            try:
                ids.append(parse(raw))
            except (TypeError, ValueError):
                continue
        if len(ids) > self.max_objects:
            raise ConditionNotSupported(
                f"{len(ids)} {resource} are reachable through {relation!r}; the row filter "
                f"is limited to {self.max_objects}",
                hint="Grant listing through a system role, or raise max_objects.",
            )
        return ids
