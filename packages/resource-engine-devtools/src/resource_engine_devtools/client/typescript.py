"""A TypeScript client of the application's HTTP API (docs/typescript-client.md).

It reads the OpenAPI document for the paths, parameters and schemas, and the
resource model for what OpenAPI can't say: the states of each machine and the
transitions each state has, which operations are transitions and actions,
and the fields lists can sort by. The result is one dependency-free file
(it uses ``fetch``)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import resources as package_files
from typing import Any

from resource_engine.errors import TITLES

from resource_engine_devtools.client.json_schema import Converter, jsdoc, type_name
from resource_engine_devtools.documentation.model import (
    DocumentationModel,
    ResourceDoc,
    StateMachineDoc,
)

#: list parameters that aren't filters
_LIST_PARAMS = frozenset({"offset", "limit", "order_by", "expand", "tenant"})
_FILTER = re.compile(r"^(?P<field>[^\[\]]+)\[(?P<op>\w+)\]$")
#: names the runtime declares: an API schema with one of them is renamed
RUNTIME_NAMES = frozenset(
    {
        "ApiError",
        "CallOptions",
        "Client",
        "ClientOptions",
        "DryRun",
        "ErrorCode",
        "Filter",
        "FilterOp",
        "FilterOps",
        "ListQuery",
        "Page",
        "Transport",
        "WriteOptions",
        "createClient",
        "listQuery",
        "path",
    }
)


def pascal(name: str) -> str:
    """``invoice_payments`` → ``InvoicePayments``."""
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[^A-Za-z0-9]+", name) if part)


def _literal(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _union(values: list[Any]) -> str:
    return " | ".join(_literal(v) for v in values) or "never"


@dataclass
class Endpoint:
    """One operation of the OpenAPI document."""

    method: str
    path: str  # as in the OpenAPI document, with its prefix
    operation: Mapping[str, Any]

    @property
    def parameters(self) -> dict[str, Mapping[str, Any]]:
        """The operation's parameters by name."""
        return {p["name"]: p for p in self.operation.get("parameters", ()) if "name" in p}

    def has(self, name: str) -> bool:
        """Whether the operation takes the parameter ``name``."""
        return name in self.parameters

    def body(self) -> tuple[Mapping[str, Any] | None, bool]:
        """The JSON request body's schema, and whether it is required."""
        body = self.operation.get("requestBody") or {}
        schema = (body.get("content") or {}).get("application/json", {}).get("schema")
        return schema, bool(body.get("required"))

    def response(self) -> Mapping[str, Any] | None:
        """The JSON schema of the successful answer, or None (no body)."""
        for status, answer in sorted((self.operation.get("responses") or {}).items()):
            if str(status).startswith("2"):
                schema = ((answer or {}).get("content") or {}).get("application/json", {})
                return schema.get("schema") if schema else None
        return None


@dataclass
class ResourceClient:
    """What the client offers for one resource."""

    doc: ResourceDoc
    base: str  # type name base: InvoiceRead → Invoice
    api: str  # the interface: InvoicesApi
    endpoints: dict[str, Endpoint] = field(default_factory=dict)  # list, get, create...
    transitions: dict[str, Endpoint] = field(default_factory=dict)
    actions: dict[str, tuple[Endpoint, bool]] = field(default_factory=dict)  # (endpoint, instance)


class _Paths:
    """Finds the OpenAPI operation for a path of the resource model, which
    writes ``{id}`` where the API writes ``{entity_id}``, and has no prefix."""

    def __init__(self, openapi: Mapping[str, Any]) -> None:
        self.paths = openapi.get("paths") or {}

    def find(self, method: str, model_path: str) -> Endpoint | None:
        found: list[str] = []
        for path, operations in self.paths.items():
            if method.lower() not in operations:
                continue
            normal = path.replace("{entity_id}", "{id}")
            if normal == model_path:
                return Endpoint(method.upper(), path, operations[method.lower()])
            prefix = normal[: -len(model_path)] if normal.endswith(model_path) else None
            if prefix and "{" not in prefix and prefix.startswith("/"):
                found.append(path)
        if not found:
            return None
        path = min(found, key=len)
        return Endpoint(method.upper(), path, self.paths[path][method.lower()])

    def at(self, method: str, path: str) -> Endpoint | None:
        operation = (self.paths.get(path) or {}).get(method.lower())
        return Endpoint(method.upper(), path, operation) if operation else None


def render_typescript(openapi: Mapping[str, Any], model: DocumentationModel) -> str:
    """The client as TypeScript source."""
    components = (openapi.get("components") or {}).get("schemas") or {}
    paths = _Paths(openapi)
    clients = [c for c in (_resource(r, paths) for r in _app_resources(model)) if c]
    overrides = {}
    for client in clients:
        read = _read_schema(client)
        for machine in client.doc.state_machines:
            if read:
                overrides[(read, machine.state_field)] = _state_type(client, machine)
    converter = Converter(components, overrides, taken=RUNTIME_NAMES)
    sections = [_resource_section(c, converter) for c in clients]
    info = openapi.get("info") or {}
    title = " ".join(str(info.get(k, "")) for k in ("title", "version")).strip()
    header = (
        f"// The TypeScript client of {title or 'the API'}.\n"
        "// Generated by `resource-engine client typescript`: don't edit it, regenerate it\n"
        "// when the API changes (docs/typescript-client.md).\n"
        "/* eslint-disable */\n\n"
    )
    runtime = package_files.files(__package__).joinpath("runtime.ts").read_text(encoding="utf-8")
    codes = _union(sorted(TITLES))
    errors = (
        f"/** The engine's error codes (docs/errors.md). */\nexport type ErrorCode = {codes};\n"
    )
    entry = _client(clients)
    schemas = converter.declarations()
    parts = [
        header,
        runtime,
        "\n",
        errors,
        "\n// ------------------------------------------------------------------ schemas\n\n",
        schemas,
        *sections,
        entry,
    ]
    return re.sub(r"\n{3,}", "\n\n", "".join(parts)).rstrip() + "\n"


def _app_resources(model: DocumentationModel) -> list[ResourceDoc]:
    # the engine's own resources (audit log, roles, API keys, documents) stay out
    return [r for r in model.resources if not r.module.startswith("resource_engine.")]


def _resource(doc: ResourceDoc, paths: _Paths) -> ResourceClient | None:
    read = next((o.output_schema for o in doc.operations if o.name in ("get", "list")), None)
    base = read.removesuffix("Read") if read and read.endswith("Read") else pascal(doc.name)
    client = ResourceClient(doc, type_name(base), f"{pascal(doc.name)}Api")
    for op in doc.operations:
        endpoint = paths.find(op.method, op.path)
        if endpoint is None:
            continue
        if op.kind == "crud":
            client.endpoints[op.name] = endpoint
        elif op.kind == "transition":
            client.transitions[op.name] = endpoint
        elif op.kind == "action":
            instance = "{id}" in op.path
            client.actions[op.name] = (endpoint, instance)
    item = client.endpoints.get("get") or next(iter(client.transitions.values()), None)
    if item is not None:
        item_path = item.path[: item.path.index("{entity_id}") + len("{entity_id}")]
        for name, suffix in (("allowed", "/transitions"), ("history", "/history")):
            found = paths.at("GET", item_path + suffix)
            if found:
                client.endpoints[name] = found
    if not (client.endpoints or client.transitions or client.actions):
        return None
    return client


def _read_schema(client: ResourceClient) -> str | None:
    for name in ("get", "list"):
        endpoint = client.endpoints.get(name)
        if endpoint is None:
            continue
        schema = endpoint.response() or {}
        if name == "list":
            ref = (schema.get("$ref") or "").rsplit("/", 1)[-1]
            return ref.removesuffix("Page") if ref.endswith("Page") else None
        ref = schema.get("$ref")
        if ref:
            return str(ref).rsplit("/", 1)[-1]
    return None


def _state_type(client: ResourceClient, machine: StateMachineDoc) -> str:
    return f"{client.base}{pascal(machine.state_field)}"


def _id_type(client: ResourceClient, converter: Converter) -> str:
    for endpoint in [*client.endpoints.values(), *client.transitions.values()]:
        param = endpoint.parameters.get("entity_id")
        if param:
            return converter.type_of(_not_null(param.get("schema", {})))
    return "string | number"


def _not_null(schema: Mapping[str, Any]) -> Mapping[str, Any]:
    """The schema without its ``null`` alternative."""
    parts = schema.get("anyOf")
    if parts:
        rest = [p for p in parts if p.get("type") != "null"]
        if len(rest) == 1:
            return {**rest[0], **{k: v for k, v in schema.items() if k not in ("anyOf",)}}
        return {**schema, "anyOf": rest}
    return schema


def _resource_section(client: ResourceClient, converter: Converter) -> str:
    doc = client.doc
    out = [
        f"\n// ------------------------------------------------------------------ {doc.name}\n\n"
    ]
    events: list[str] = []
    for machine in doc.state_machines:
        state = _state_type(client, machine)
        states = [s.id for s in machine.states]
        out.append(
            jsdoc([f"The states of `{machine.state_field}` ({machine.machine or machine.name})."])
        )
        out.append(f"export type {state} = {_union(states)};\n")
        machine_events = list(dict.fromkeys(t.event for t in machine.transitions))
        events.extend(machine_events)
        out.append(f"export type {state}Event = {_union(machine_events)};\n")
        out.append(
            jsdoc(
                [
                    f"The transitions each `{machine.state_field}` has. Guards may still "
                    "refuse one: the server decides."
                ]
            )
        )
        rows = []
        for s in states:
            leaving = list(dict.fromkeys(t.event for t in machine.transitions if t.source == s))
            rows.append(f"  {_key(s)}: {_union(leaving)};")
        out.append(f"export interface {state}Transitions {{\n" + "\n".join(rows) + "\n}\n")
    if events:
        unique = list(dict.fromkeys(events))
        out.append(f"export type {client.base}Transition = {_union(unique)};\n")
    listing = client.endpoints.get("list")
    if listing:
        out.append(_where(client, listing, converter))
        out.append(f"export type {client.base}SortField = {_union(doc.sortable)};\n")
    out.append(_interface(client, converter))
    out.append(_implementation(client, converter))
    return "".join(out)


def _where(client: ResourceClient, listing: Endpoint, converter: Converter) -> str:
    """The filters of a list: ``{ status?: Filter<InvoiceStatus, "ne" | "in"> }``."""
    states = {m.state_field: _state_type(client, m) for m in client.doc.state_machines}
    fields: dict[str, dict[str, Any]] = {}
    for name, param in listing.parameters.items():
        if param.get("in") != "query" or name in _LIST_PARAMS:
            continue
        match = _FILTER.match(name)
        key, op = (match["field"], match["op"]) if match else (name, "eq")
        entry = fields.setdefault(key, {"ops": [], "schema": None, "rank": 9, "doc": None})
        entry["ops"].append(op)
        # the value's type: from the field itself, else a comparison; in/nin are text
        rank = 0 if op == "eq" else 2 if op in ("in", "nin") else 1
        if rank < entry["rank"]:
            entry["schema"], entry["rank"] = param.get("schema", {}), rank
        if op == "eq":
            entry["doc"] = param.get("description")
    lines = []
    for key, entry in fields.items():
        value = states.get(key) or converter.type_of(_not_null(entry["schema"] or {}), "  ")
        ops = entry["ops"]
        if ops == ["eq"]:
            filter_type = value
        elif "eq" in ops:
            filter_type = f"Filter<{value}, {_union(ops)}>"
        else:
            filter_type = f"FilterOps<{value}, {_union(ops)}>"
        doc = jsdoc([entry["doc"]] if entry["doc"] else [], "  ")
        lines.append(f"{doc}  {_key(key)}?: {filter_type};")
    body = "\n".join(lines)
    return (
        f"export interface {client.base}Where {{\n{body}\n}}\n"
        if lines
        else (f"export type {client.base}Where = Record<string, never>;\n")
    )


def _key(name: str) -> str:
    return name if re.match(r"^[A-Za-z_$][A-Za-z0-9_$]*$", name) else json.dumps(name)


def _response(endpoint: Endpoint, converter: Converter) -> str:
    schema = endpoint.response()
    return converter.type_of(schema) if schema else "void"


def _write_signatures(name: str, params: list[str], result: str, endpoint: Endpoint) -> list[str]:
    """A write's signatures: with ``dryRun: true`` it gives a ``DryRun``."""
    lead = ", ".join(params)
    sep = ", " if lead else ""
    if not endpoint.has("dry_run"):
        options = f'{sep}options?: Omit<WriteOptions, "dryRun">'
        return [f"{name}({lead}{options}): Promise<{result}>;"]
    return [
        f"{name}({lead}{sep}options: WriteOptions & {{ dryRun: true }}): "
        f"Promise<DryRun<{result}>>;",
        f"{name}({lead}{sep}options?: WriteOptions & {{ dryRun?: false }}): Promise<{result}>;",
    ]


def _body_param(endpoint: Endpoint, converter: Converter) -> str | None:
    schema, required = endpoint.body()
    if schema is None:
        return None
    return f"data{'' if required else '?'}: {converter.type_of(schema)}"


def _interface(client: ResourceClient, converter: Converter) -> str:
    doc, ids = client.doc, _id_type(client, converter)
    read = _read_schema(client)
    record = converter.ref(read) if read else "unknown"
    members: list[str] = []
    e = client.endpoints
    query = f"ListQuery<{client.base}Where, {client.base}SortField>"
    if "list" in e:
        members.append(jsdoc([f"One page of {doc.name}."], "  "))
        members.append(
            f"  list(query?: {query}, options?: CallOptions): Promise<Page<{record}>>;\n"
        )
        members.append(jsdoc([f"Every {doc.name} record the query matches, page by page."], "  "))
        members.append(
            f"  listAll(query?: {query}, options?: CallOptions): AsyncGenerator<{record}>;\n"
        )
    if "get" in e:
        expand = " & { expand?: string[] }" if e["get"].has("expand") else ""
        members.append(f"  get(id: {ids}, options?: CallOptions{expand}): Promise<{record}>;\n")
    if "create" in e:
        body = _body_param(e["create"], converter) or "data: unknown"
        for line in _write_signatures(
            "create", [body], _response(e["create"], converter), e["create"]
        ):
            members.append(f"  {line}\n")
    if "update" in e:
        body = _body_param(e["update"], converter) or "data: unknown"
        sigs = _write_signatures(
            "update", [f"id: {ids}", body], _response(e["update"], converter), e["update"]
        )
        members.extend(f"  {line}\n" for line in sigs)
    if "delete" in e:
        sigs = _write_signatures("delete", [f"id: {ids}"], "void", e["delete"])
        members.extend(f"  {line}\n" for line in sigs)
    if client.transitions:
        members.append(jsdoc(["The transitions of the state machines."], "  "))
        members.append("  transitions: {\n")
        for name, endpoint in client.transitions.items():
            params = [f"id: {ids}"]
            data = _body_param(endpoint, converter)
            if data:
                params.append(data)
            for line in _write_signatures(
                _key(name), params, _response(endpoint, converter), endpoint
            ):
                members.append(f"    {line}\n")
        members.append("  };\n")
    if "allowed" in e:
        events = f"{client.base}Transition" if doc.state_machines else "string"
        members.append(jsdoc(["The transitions the record allows now, guards included."], "  "))
        members.append(
            f"  allowedTransitions(id: {ids}, options?: CallOptions): Promise<{events}[]>;\n"
        )
    if "history" in e:
        machines = _union([m.machine or m.name for m in doc.state_machines])
        result = _response(e["history"], converter)
        members.append(jsdoc(["The states the record went through, oldest first."], "  "))
        members.append(
            f"  history(id: {ids}, options?: CallOptions & {{ machine?: {machines} }}): "
            f"Promise<{result}>;\n"
        )
    if client.actions:
        members.append("  actions: {\n")
        for name, (endpoint, instance) in client.actions.items():
            params = [f"id: {ids}"] if instance else []
            data = _body_param(endpoint, converter)
            if data:
                params.append(data)
            for line in _write_signatures(
                _key(name), params, _response(endpoint, converter), endpoint
            ):
                members.append(f"    {line}\n")
        members.append("  };\n")
    summary = doc.doc.summary
    head = jsdoc([f"The `{doc.name}` resource." + (f" {summary}" if summary else "")])
    return f"{head}export interface {client.api} {{\n{''.join(members)}}}\n\n"


def _call(endpoint: Endpoint, *, id_: bool, body: bool, query: str = "") -> str:
    path = (
        f"path({json.dumps(endpoint.path)}, {{ entity_id: id }})"
        if id_
        else json.dumps(endpoint.path)
    )
    parts = [f'method: "{endpoint.method}"', f"path: {path}"]
    if query:
        parts.append(f"query: {query}")
    if body:
        parts.append("body: data")
    parts.append("options")
    return "{ " + ", ".join(parts) + " }"


def _implementation(client: ResourceClient, converter: Converter) -> str:
    ids = _id_type(client, converter)
    read = _read_schema(client)
    record = converter.ref(read) if read else "unknown"
    query = f"ListQuery<{client.base}Where, {client.base}SortField>"
    e = client.endpoints
    lines: list[str] = []
    if "list" in e:
        lines.append(
            f"    list: (query?: {query}, options?: CallOptions) =>\n"
            f"      t.read<Page<{record}>>"
            f"({_call(e['list'], id_=False, body=False, query='listQuery(query)')}),"
        )
        lines.append(
            f"    listAll: (query?: {query}, options?: CallOptions) =>\n"
            f"      t.all<{record}>({json.dumps(e['list'].path)}, listQuery(query), options),"
        )
    if "get" in e:
        expand = " & { expand?: string[] }" if e["get"].has("expand") else ""
        q = '{ expand: options?.expand?.join(",") }' if expand else ""
        lines.append(
            f"    get: (id: {ids}, options?: CallOptions{expand}) =>\n"
            f"      t.read<{record}>({_call(e['get'], id_=True, body=False, query=q)}),"
        )
    for name, has_id in (("create", False), ("update", True), ("delete", True)):
        if name not in e:
            continue
        endpoint = e[name]
        body = endpoint.body()[0] is not None
        params = ([f"id: {ids}"] if has_id else []) + (["data: any"] if body else [])
        params.append("options?: WriteOptions")
        lines.append(
            f"    {name}: ({', '.join(params)}) =>\n"
            f"      t.write({_call(endpoint, id_=has_id, body=body)}),"
        )
    for group, items in (
        ("transitions", {n: (ep, True) for n, ep in client.transitions.items()}),
        ("actions", client.actions),
    ):
        if not items:
            continue
        lines.append(f"    {group}: {{")
        for name, (endpoint, instance) in items.items():
            body = endpoint.body()[0] is not None
            params = ([f"id: {ids}"] if instance else []) + (["data?: any"] if body else [])
            params.append("options?: WriteOptions")
            lines.append(
                f"      {_key(name)}: ({', '.join(params)}) =>\n"
                f"        t.write({_call(endpoint, id_=instance, body=body)}),"
            )
        lines.append("    },")
    if "allowed" in e:
        events = f"{client.base}Transition" if client.doc.state_machines else "string"
        lines.append(
            f"    allowedTransitions: (id: {ids}, options?: CallOptions) =>\n"
            f"      t.read<{events}[]>({_call(e['allowed'], id_=True, body=False)}),"
        )
    if "history" in e:
        machines = _union([m.machine or m.name for m in client.doc.state_machines])
        result = _response(e["history"], converter)
        lines.append(
            f"    history: (id: {ids}, options?: CallOptions & {{ machine?: {machines} }}) =>\n"
            f"      t.read<{result}>"
            f"({_call(e['history'], id_=True, body=False, query='{ machine: options?.machine }')}),"
        )
    members = "\n".join(lines)
    return (
        f"function {_factory(client)}(t: Transport): {client.api} {{\n"
        f"  return {{\n{members}\n  }};\n}}\n"
    )


def _factory(client: ResourceClient) -> str:
    return f"{client.doc.name.replace('-', '_')}Api"


def _client(clients: list[ResourceClient]) -> str:
    members = "".join(f"  {_key(c.doc.name)}: {c.api};\n" for c in clients)
    built = "".join(f"    {_key(c.doc.name)}: {_factory(c)}(t),\n" for c in clients)
    return (
        "\n// ------------------------------------------------------------------ the client\n\n"
        "/** The API, one object per resource. */\n"
        f"export interface Client {{\n{members}}}\n\n"
        "/** A client of the API: "
        '`createClient({ baseUrl: "https://api.example.com", token })`. */\n'
        "export function createClient(options: ClientOptions): Client {\n"
        "  const t = new Transport(options);\n"
        f"  return {{\n{built}  }};\n}}\n"
    )
