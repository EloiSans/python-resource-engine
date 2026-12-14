"""One client per interface, all answering the same ``Call`` the same way.

``Core`` calls the ``ResourceManager`` directly: it is the reference. ``Rest``
goes through the FastAPI routes, ``GraphQL`` through the generated schema and
``Mcp`` through the MCP server's tool calls, each as the given caller. Every
answer is an ``Answer``: the error code (``"ok"`` when it worked) and the
data, normalised so the interfaces compare (snake_case keys, no nulls, so a
hidden field reads the same whether an interface omits it or sends null).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI, Request
from graphql import (
    GraphQLList,
    GraphQLNonNull,
    GraphQLObjectType,
)
from pydantic import BaseModel
from resource_engine import ListQuery
from resource_engine.application.relations import dump_read
from resource_engine.domain import DomainError
from resource_engine.errors import ResourceEngineError
from resource_engine_fastapi import mount_resources
from resource_engine_graphql import GraphQLAdapter
from resource_engine_mcp import ResourceMcpServer
from world import World


@dataclass(frozen=True)
class Call:
    """One operation, interface-neutral."""

    op: str  # list, get, create, update, delete, transition, action, related
    resource: str
    id: Any = None  # an int, or a UUID
    data: dict[str, Any] | None = None
    name: str | None = None  # transition event, action or relation
    filters: dict[str, Any] = field(default_factory=dict)
    order_by: tuple[str, ...] = ()
    expand: tuple[str, ...] = ()
    search: str | None = None

    def __str__(self) -> str:
        parts = [self.op, self.resource]
        if self.id is not None:
            parts.append(str(self.id))
        if self.name:
            parts.append(self.name)
        for label, value in (("filters", self.filters), ("order", self.order_by),
                             ("expand", self.expand), ("search", self.search),
                             ("data", self.data)):  # fmt: skip
            if value:
                parts.append(f"{label}={value}")
        return " ".join(parts)


@dataclass(frozen=True)
class Answer:
    code: str
    data: Any = None


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def normalise(value: Any) -> Any:
    """JSON-like, snake_case keys, without nulls; pages as ``{total, items}``."""
    if isinstance(value, BaseModel):
        value = dump_read(value)  # with expansions, as the adapters send them
    if isinstance(value, dict):
        if "items" in value and "total" in value:
            return {"total": value["total"], "items": [normalise(i) for i in value["items"]]}
        return {_snake(k): normalise(v) for k, v in value.items() if v is not None}
    if isinstance(value, list | tuple):
        return [normalise(v) for v in value]
    return json.loads(json.dumps(value, default=str))


def _code(exc: BaseException) -> str:
    if isinstance(exc, ResourceEngineError | DomainError):
        return str(exc.code)
    return "RE-E000"  # anything else is an internal error


# ------------------------------------------------------------------- core


class Core:
    name = "core"

    def __init__(self, world: World) -> None:
        self.m = world.manager

    async def run(self, call: Call, actor: Any) -> Answer:
        m, kw = self.m, {"actor": actor}
        try:
            if call.op == "list":
                query = ListQuery(
                    filters=call.filters, order_by=list(call.order_by), search=call.search
                )
                page = await m.list(call.resource, query, expand=call.expand, **kw)
                value: Any = {"total": page.total, "items": list(page.items)}
            elif call.op == "related":
                query = ListQuery(filters=call.filters, order_by=list(call.order_by))
                page = await m.list_related(call.resource, call.id, call.name, query, **kw)
                value = {"total": page.total, "items": list(page.items)}
            elif call.op == "get":
                value = await m.get(call.resource, call.id, expand=call.expand, **kw)
            elif call.op == "create":
                value = await m.create(call.resource, call.data, **kw)
            elif call.op == "update":
                value = await m.update(call.resource, call.id, call.data, **kw)
            elif call.op == "delete":
                await m.delete(call.resource, call.id, **kw)
                value = None
            elif call.op == "transition":
                value = await m.transition(call.resource, call.id, call.name, call.data, **kw)
            elif call.op == "action":
                value = await m.run_action(call.resource, call.id, call.name, call.data, **kw)
            else:  # pragma: no cover - a mistake in the suite
                raise AssertionError(call.op)
        except Exception as exc:
            return Answer(_code(exc))
        return Answer("ok", normalise(value))


# ------------------------------------------------------------------- REST


_TOKENS: dict[str, Any] = {}


def _token(actor: Any) -> str | None:
    if actor is None:
        return None
    _TOKENS[actor.subject] = actor
    return actor.subject


async def _actor(request: Request) -> Any:
    header = request.headers.get("authorization")
    return _TOKENS.get(header.removeprefix("Bearer ")) if header else None


class Rest:
    name = "rest"

    def __init__(self, world: World) -> None:
        app = FastAPI()
        mount_resources(app, world.registry, world.manager, actor_dependency=_actor)
        self.transport = httpx.ASGITransport(app=app)

    async def run(self, call: Call, actor: Any) -> Answer:
        token = _token(actor)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = f"/{call.resource}"
        params: dict[str, Any] = {
            k: ",".join(map(str, v)) if isinstance(v, list) else v for k, v in call.filters.items()
        }
        if call.search is not None:
            params["q"] = call.search
        if call.order_by:
            params["order_by"] = ",".join(call.order_by)
        if call.expand:
            params["expand"] = ",".join(call.expand)
        method, path, body = "GET", base, None
        if call.op == "get":
            path = f"{base}/{call.id}"
        elif call.op == "related":
            path = f"{base}/{call.id}/{call.name}"
        elif call.op == "create":
            method, body = "POST", call.data
        elif call.op == "update":
            method, path, body = "PATCH", f"{base}/{call.id}", call.data
        elif call.op == "delete":
            method, path = "DELETE", f"{base}/{call.id}"
        elif call.op == "transition":
            method, path, body = "POST", f"{base}/{call.id}/transitions/{call.name}", call.data
        elif call.op == "action":
            method, path, body = "POST", f"{base}/{call.id}/actions/{call.name}", call.data
        async with httpx.AsyncClient(transport=self.transport, base_url="http://api") as client:
            response = await client.request(
                method, path, params=params, json=body if body is not None else None,
                headers=headers,
            )  # fmt: skip
        if response.status_code >= 400:
            try:
                return Answer(response.json()["error"]["code"])
            except (ValueError, KeyError, TypeError):
                return Answer(f"HTTP {response.status_code}")
        if response.status_code == 204 or not response.content:
            return Answer("ok", None)
        return Answer("ok", normalise(response.json()))


# ---------------------------------------------------------------- GraphQL


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(p.title() for p in rest)


def _type_name(resource: str) -> str:
    singular = resource.removesuffix("s")
    return "".join(p.title() for p in singular.split("_"))


def _literal(value: Any) -> str:
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_camel(k)}: {_literal(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_literal(v) for v in value) + "]"
    return json.dumps(value, default=str)  # UUIDs as text


def _unwrap(gtype: Any) -> Any:
    while isinstance(gtype, GraphQLNonNull | GraphQLList):
        gtype = gtype.of_type
    return gtype


class GraphQL:
    name = "graphql"

    def __init__(self, world: World) -> None:
        self.adapter = GraphQLAdapter(world.registry, world.manager)
        self.schema = self.adapter.schema
        self.registry = world.registry

    def _scalars(self, gtype: GraphQLObjectType) -> list[str]:
        """The type's own record fields (not computed ones like allowedTransitions)."""
        resource = next((d for d in self.registry if _type_name(d.name) == gtype.name), None)
        read = set(resource.schemas["read"].model_fields) if resource else None
        return [
            name
            for name, f in gtype.fields.items()
            if not isinstance(_unwrap(f.type), GraphQLObjectType)
            and not f.args
            and (read is None or _snake(name) in read)
        ]

    def _selection(self, resource: str, expand: tuple[str, ...] = ()) -> str:
        gtype = self.schema.get_type(_type_name(resource))
        assert isinstance(gtype, GraphQLObjectType), resource
        parts = self._scalars(gtype)
        definition = self.registry.get(resource)
        for relation in expand:
            camel = _camel(relation)
            if relation in definition.references:
                target = definition.references[relation].target
                parts.append(f"{camel} {{ {self._selection(target)} }}")
            else:  # a reverse relation: a page
                field_type = _unwrap(gtype.fields[camel].type)
                items = _unwrap(field_type.fields["items"].type)
                parts.append(f"{camel} {{ total items {{ {' '.join(self._scalars(items))} }} }}")
        return " ".join(parts)

    def _field(self, call: Call) -> tuple[str, str, str]:
        """(operation type, root field, selection)."""
        type_name = _type_name(call.resource)
        one = self._selection(call.resource, call.expand)
        if call.op == "list":
            args = []
            if call.filters:
                args.append(f"filter: {self._filter(call.filters)}")
            if call.order_by:
                args.append(f"orderBy: {_literal(list(call.order_by))}")
            if call.search is not None:
                args.append(f"search: {_literal(call.search)}")
            head = f"{_camel(call.resource)}({', '.join(args)})" if args else _camel(call.resource)
            return "query", head, f"{{ total items {{ {one} }} }}"
        if call.op == "get":
            return (
                "query",
                f"{_camel(call.resource.removesuffix('s'))}(id: {_literal(call.id)})",
                f"{{ {one} }}",
            )
        if call.op == "related":
            owner = self.registry.get(call.resource)
            target = owner.name
            relation = _camel(call.name or "")
            gtype = self.schema.get_type(type_name)
            items = _unwrap(_unwrap(gtype.fields[relation].type).fields["items"].type)  # type: ignore[union-attr]
            inner = f"{relation} {{ total items {{ {' '.join(self._scalars(items))} }} }}"
            head = f"{_camel(target.removesuffix('s'))}(id: {_literal(call.id)})"
            return "query", head, f"{{ {inner} }}"
        data = f"data: {_literal(call.data)}" if call.data else None
        if call.op == "create":
            return "mutation", f"create{type_name}({data})", f"{{ {one} }}"
        if call.op == "update":
            return "mutation", f"update{type_name}(id: {_literal(call.id)}, {data})", f"{{ {one} }}"
        if call.op == "delete":
            return "mutation", f"delete{type_name}(id: {_literal(call.id)})", ""
        args = ", ".join(a for a in (f"id: {_literal(call.id)}", data) if a)
        name = _camel(call.name or "")
        action = self.registry.get(call.resource).actions.get(call.name or "")
        if call.op == "action" and action is not None and not action.returns_record:
            return "mutation", f"{name}{type_name}({args})", ""  # a JSON result
        return "mutation", f"{name}{type_name}({args})", f"{{ {one} }}"

    def _filter(self, filters: dict[str, Any]) -> str:
        nested: dict[str, Any] = {}
        for key, value in filters.items():
            relation, _, fld = key.partition(".")
            key = re.sub(r"\[(\w+)\]$", r"_\1", key)  # budget[gte] -> budgetGte
            if fld:
                nested.setdefault(relation, {})[fld] = value
            else:
                nested[key] = value
        return _literal(nested)

    async def run(self, call: Call, actor: Any) -> Answer:
        kind, head, selection = self._field(call)
        document = f"{kind} {{ {head} {selection} }}"
        result = await self.adapter.execute(document, actor=actor)
        errors = result.get("errors")
        if errors:
            extensions = errors[0].get("extensions") or {}
            return Answer(extensions.get("code") or f"GRAPHQL: {errors[0].get('message')}")
        value = next(iter((result.get("data") or {}).values()), None)
        if call.op == "related" and isinstance(value, dict):
            value = value.get(_camel(call.name or ""))
        if call.op == "delete":
            return Answer("ok", None)
        return Answer("ok", normalise(value))


# -------------------------------------------------------------------- MCP


class Mcp:
    name = "mcp"

    def __init__(self, world: World) -> None:
        self.server = ResourceMcpServer(world.registry, world.manager)

    async def run(self, call: Call, actor: Any) -> Answer:
        suffix = {
            "transition": f"transition_{call.name}",
            "action": f"action_{call.name}",
            "related": call.name,
        }.get(call.op, call.op)
        tool = self.server.tools.get(f"{call.resource}_{suffix}")
        if tool is None:
            return Answer(f"no tool {call.resource}_{suffix}")
        args: dict[str, Any] = {}
        if call.id is not None:
            args["id"] = call.id if isinstance(call.id, int) else str(call.id)  # JSON
        if call.data is not None:
            args["data"] = call.data
        if call.filters:
            args["filters"] = call.filters
        if call.order_by:
            args["order_by"] = list(call.order_by)
        if call.search is not None:
            args["search"] = call.search
        if call.expand:
            args["expand"] = list(call.expand)
        result = await self.server.call(tool, args, actor=actor)
        content = result.structured_content
        if result.is_error:
            return Answer((content or {}).get("error", {}).get("code", "MCP error"))
        if call.op == "delete":
            return Answer("ok", None)
        if isinstance(content, dict) and set(content) == {"result"}:
            content = content["result"]
        return Answer("ok", normalise(content))


INTERFACES = (Rest, GraphQL, Mcp)
