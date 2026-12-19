"""Generate FastAPI routes from registered resources.

FastAPI only adapts HTTP to ``ResourceManager`` calls: no business logic lives here.
Endpoints are built with explicit signatures so that FastAPI validates bodies with
the resource's Pydantic schemas and documents them in OpenAPI.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal, Union

from fastapi import (
    APIRouter,
    Body,
    Depends,
    FastAPI,
    Header,
    Path,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel, create_model
from resource_engine import ListQuery, ResourceDefinition, ResourceManager, ResourceRegistry
from resource_engine.errors import InvalidQuery
from resource_engine.integration import (
    EXPAND_PAGE_SIZE,
    IDEMPOTENCY_KEY_PATTERN,
    dump_read,
    needs_dump,
)
from resource_engine.security import SecurityConfig
from resource_engine.versions import ApiVersion, Deprecation

from resource_engine_fastapi.documents import (
    add_owner_document_routes,
    build_document_content_router,
)
from resource_engine_fastapi.errors import install_exception_handlers
from resource_engine_fastapi.exports import ExportJobOut, build_export_router, printout_routes
from resource_engine_fastapi.schemas import INT64_MAX, INT64_MIN

type ActorDependency = Callable[..., Any]


def _limit_query(manager: ResourceManager, definition: ResourceDefinition) -> Any:
    """``limit``: 1 to the resource's largest page (``ResourceLimits`` included)."""
    largest = manager.page_size_limit(definition)
    return Query(min(50, largest), ge=1, le=largest)


_KW = inspect.Parameter.KEYWORD_ONLY


def _no_actor() -> None:
    return None


def _order_query(definition: ResourceDefinition) -> Any:
    """``order_by``: its sortable fields in the OpenAPI document (a pattern, so
    clients and contract tests know them); the engine checks it (400 RE-E103)."""
    fields = "|".join(re.escape(f) for f in definition.sortable)
    pattern = f"^-?({fields})(,-?({fields}))*$" if fields else "^$"
    return Query(
        None,
        description="Comma-separated fields; prefix '-' for descending. Sortable: "
        + (", ".join(definition.sortable) or "none"),
        json_schema_extra={"pattern": pattern},
    )


#: How deep ``expand`` nests (the engine's ``MAX_EXPAND_DEPTH``).
EXPAND_DEPTH = 3


def _up_to(limit: int) -> str:
    """A regex for the integers 1 to ``limit`` (no leading zeros)."""
    digits = str(limit)
    parts = ["[1-9]" + r"\d" * (n - 1) for n in range(1, len(digits))]
    for i, ch in enumerate(digits):
        lowest = 1 if i == 0 else 0
        if int(ch) > lowest:
            rest = r"\d" * (len(digits) - i - 1)
            parts.append(f"{digits[:i]}[{lowest}-{int(ch) - 1}]{rest}")
    parts.append(digits)
    return "(?:" + "|".join(parts) + ")"


def _expand_pattern(manager: ResourceManager, definition: ResourceDefinition) -> str | None:
    """The ``expand`` values the engine accepts, as a regex: relation names,
    ``:size`` on reverse ones (1 to their page size), nested with dots."""
    limits = manager.resource_limits
    depth = EXPAND_DEPTH if limits is None else min(EXPAND_DEPTH, limits.max_expand_depth)
    registry = manager.registry

    def item(d: ResourceDefinition, levels: int) -> str | None:
        alternatives = []
        relations = [(n, r.target, False) for n, r in d.references.items()]
        relations += [(n, r.owner, True) for n, r in manager.reverse.get(d.name, {}).items()]
        for name, target, sized in sorted(relations):
            related = registry.get(target)
            text = re.escape(name)
            if sized:
                text += f"(?::{_up_to(manager.page_size_limit(related))})?"
            nested = item(related, levels - 1) if levels > 1 else None
            alternatives.append(text + (rf"(?:\.{nested})?" if nested else ""))
        return "(?:" + "|".join(alternatives) + ")" if alternatives else None

    one = item(definition, depth)
    return f"^{one}(?:,{one})*$" if one else None


def _param(name: str, annotation: Any, default: Any) -> inspect.Parameter:
    return inspect.Parameter(name, _KW, annotation=annotation, default=default)


def _query_filters(kw: Mapping[str, Any]) -> dict[str, Any]:
    """The manager's filters from a list endpoint's parameters: equalities,
    ``<relation>.<field>`` and ``<field>[<op>]``."""
    filters: dict[str, Any] = {}
    for k, v in kw.items():
        if v is None:
            continue
        if k.startswith("filter__"):
            filters[k.removeprefix("filter__")] = v
        elif k.startswith("related__"):
            relation, _, fld = k.removeprefix("related__").partition("__")
            filters[f"{relation}.{fld}"] = v
        elif k.startswith("op__"):
            fld, _, op = k.removeprefix("op__").rpartition("__")
            filters[f"{fld}[{op}]"] = v
    return filters


#: One value of an ``in`` / ``nin`` list, by the field's JSON Schema type or
#: format: a subset of what the engine takes, so that every match is valid
#: (dates stop at day 28, integers at 18 digits).
_DATE = r"[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|1[0-9]|2[0-8])"
_ITEM_PATTERNS = {
    "integer": r"-?[0-9]{1,18}",  # within 64 bits, as the databases store them
    "number": r"-?[0-9]+(\.[0-9]+)?",
    "boolean": "true|false",
    "date": _DATE,
    "date-time": _DATE + r"T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z",
    "uuid": r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
}


def _item_pattern(schema: Mapping[str, Any]) -> str | None:
    """A regex for one value of a comma-separated list of ``schema``'s type
    (``None`` when it can't say)."""
    branches = [b for b in schema.get("anyOf", [schema]) if b.get("type") != "null"]
    if len(branches) != 1:
        return None
    one = branches[0]
    if "enum" in one or "const" in one:
        values = one.get("enum", [one.get("const")])
        if all(isinstance(v, str) and "," not in v for v in values):
            return "|".join(re.escape(v) for v in values)
        return None
    if one.get("format") in _ITEM_PATTERNS:
        return _ITEM_PATTERNS[one["format"]]
    if one.get("type") == "string" and not one.get("pattern"):
        return "[^,]*"
    return _ITEM_PATTERNS.get(one.get("type", ""))


#: The range of the widest integer the databases store (64 bits): an integer
#: filter outside it is refused (422) and its bounds are in the document.


def _filter_query(annotation: Any, **kwargs: Any) -> Any:
    """The ``Query`` of a one-value filter on a field of type ``annotation``:
    within 64 bits when it holds an integer, as the ``in`` lists are."""
    from pydantic import TypeAdapter

    try:
        schema = TypeAdapter(annotation).json_schema()
    except Exception:  # a type without a JSON Schema: no bounds
        schema = {}
    branches = [b for b in schema.get("anyOf", [schema]) if b.get("type") != "null"]
    if len(branches) == 1 and branches[0].get("type") == "integer":
        kwargs.setdefault("ge", INT64_MIN)
        kwargs.setdefault("le", INT64_MAX)
    return Query(None, **kwargs)


def _list_pattern(annotation: Any) -> str | None:
    """``in`` / ``nin``: comma-separated values of the field's type, as a regex."""
    from pydantic import TypeAdapter

    try:
        schema = TypeAdapter(annotation).json_schema()
    except Exception:  # a type without a JSON Schema: say nothing
        return None
    item = _item_pattern(schema)
    return f"^({item})(,({item}))*$" if item else None


def _operator_params(fld: str, annotation: Any) -> list[inspect.Parameter]:
    """``amount[gte]``-style query parameters for one filterable field: the
    comparisons for ordered types, ``ne``, and ``in`` and ``nin`` as
    comma-separated values."""
    from resource_engine.integration import operators_for

    params = []
    for op in operators_for(annotation):
        listed = op in ("in", "nin")
        params.append(
            _param(
                f"op__{fld}__{op}",
                (str if listed else annotation) | None,
                _filter_query(
                    str if listed else annotation,
                    alias=f"{fld}[{op}]",
                    description=f"{fld} {op}" + (" (comma-separated values)" if listed else ""),
                    json_schema_extra=(
                        {"pattern": pattern}
                        if listed and (pattern := _list_pattern(annotation))
                        else None
                    ),
                ),
            )
        )
    return params


def _endpoint(
    fn: Callable[..., Any], params: list[inspect.Parameter], name: str
) -> Callable[..., Any]:
    fn.__signature__ = inspect.Signature(params)  # type: ignore[attr-defined]
    fn.__name__ = name
    return fn


def _summary(text: str | None) -> str | None:
    return text.strip().splitlines()[0] if text and text.strip() else None


def _dump(value: Any) -> Any:
    return dump_read(value)


def _respond(
    value: Any,
    status_code: int = 200,
    *,
    version_field: str | None = None,
    response: Response | None = None,
) -> Any:
    """Results with hidden fields (field-level permissions) or expanded related
    records are serialized directly, bypassing response-model validation, which
    would require the hidden fields and drop the expansions. Versioned
    resources answer with ``ETag: "<version>"``."""
    version = getattr(value, version_field, None) if version_field else None
    etag = None if version is None else f'"{version}"'
    if needs_dump(value):
        reply = JSONResponse(_dump(value), status_code=status_code)
        if etag:
            reply.headers["ETag"] = etag
        return reply
    if etag and response is not None:
        response.headers["ETag"] = etag
    return value


async def _write(manager: ResourceManager, kw: dict[str, Any], call: Callable[[], Any]) -> Any:
    """Run a write; a dry run keeps the names of the events it would have
    published in ``kw``, for :func:`_mark_dry_run`."""
    if not kw.get("dry_run"):
        return await call()
    async with manager.dry_run() as rehearsal:
        result = await call()
    kw["dry_run_events"] = rehearsal.event_names
    return result


def _mark_dry_run(value: Any, kw: dict[str, Any]) -> Any:
    """A dry run's answer carries ``Dry-Run: true``, and ``Dry-Run-Events``
    with the events it would have published (docs/dry-runs.md)."""
    if kw.get("dry_run"):
        target = value if isinstance(value, Response) else kw.get("response")
        if target is not None:
            target.headers["Dry-Run"] = "true"
            target.headers["Dry-Run-Events"] = ", ".join(kw.get("dry_run_events", ()))
    return value


def parse_if_match(value: str | None) -> int | None:
    """``If-Match: "3"`` (or ``W/"3"``) → 3; ``*`` or no header → ``None``."""
    if value is None or value.strip() == "*":
        return None
    token = value.split(",")[0].strip().removeprefix("W/").strip('"')
    try:
        return int(token)
    except ValueError:
        raise InvalidQuery(
            f"If-Match {value!r} is not a version ETag",
            hint='Send the ETag the record was read with, e.g. If-Match: "3".',
        ) from None


def _respond_page(page: dict[str, Any]) -> Any:
    items = page["items"]
    if not any(needs_dump(i) for i in items):
        return page
    return JSONResponse({**page, "items": [_dump(i) for i in items]})


def _page_model(read: Any, name: str | None = None) -> type[BaseModel]:
    return create_model(
        f"{name or read.__name__}Page",
        items=(list[read], ...),
        total=(int, ...),
        offset=(int, ...),
        limit=(int, ...),
    )


def registry_of(manager: ResourceManager) -> ResourceRegistry:
    """The registry the manager serves."""
    return manager.registry


def build_resource_router(
    definition: ResourceDefinition,
    manager: ResourceManager,
    *,
    actor_dependency: ActorDependency = _no_actor,
    api_version: ApiVersion | None = None,
    deprecation: Deprecation | None = None,
) -> APIRouter:
    """Routes for one resource: CRUD, ``/transitions/<event>`` and ``/actions/<name>``.

    ``actor_dependency`` is a FastAPI dependency whose result is passed to the
    manager as ``actor``. It is the integration point for authentication; the
    engine does not interpret it yet.

    ``api_version``: serve an older version of the resource's API (its
    schemas, converting input and output); ``deprecation`` marks the routes
    deprecated in the OpenAPI document (docs/versioning.md).
    """
    name = definition.name
    deprecation = deprecation or definition.resource_cls.deprecation
    router = APIRouter(
        prefix=f"/{name}",
        tags=[name],
        deprecated=True if deprecation is not None else None,
    )
    schemas = (
        {
            role: api_version.schema(role, definition.schemas)
            for role in ("read", "create", "update")
            if api_version.schema(role, definition.schemas) is not None
        }
        if api_version is not None
        else definition.schemas
    )
    id_param = _param("entity_id", definition.id_type, Path(...))
    actor_param = _param("actor", Any, Depends(actor_dependency))
    # tenant-scoped resources: cross-tenant callers may name a tenant
    tenant_params = (
        [
            _param(
                "tenant",
                str | None,
                Query(None, description="Tenant to act on (cross-tenant callers)"),
            )
        ]
        if definition.tenant_field
        else []
    )
    read = schemas.get("read")
    # a base resource answers with each record's subtype schema
    subtypes = (
        [d.schemas["read"] for d in registry_of(manager).subtypes(name).values()]
        if api_version is None
        else []
    )
    out: Any = Union[tuple(subtypes)] if subtypes else read  # noqa: UP007
    to_read = api_version.to_read if api_version is not None else None
    docs = definition.operation_docs
    version_field = definition.version_field
    # versioned resources: responses carry ETag, writes accept If-Match
    response_param = _param("response", Response, inspect.Parameter.empty)
    match_params = (
        [
            _param(
                "if_match",
                str | None,
                Header(
                    None,
                    alias="If-Match",
                    description="ETag of the record as read; a stale one is refused (409)",
                    json_schema_extra={"pattern": r'^(\*|(W/)?"[0-9]+")$'},
                ),
            )
        ]
        if version_field
        else []
    )

    # every write accepts Idempotency-Key: a retry returns the first result
    key_params = [
        _param(
            "idempotency_key",
            str | None,
            Header(
                None,
                alias="Idempotency-Key",
                description="Retry-safe key of 1 to 255 printable ASCII characters, no "
                "spaces: the same request with the same key runs once and later calls "
                "return its result; another request with it is refused (422)",
                # the engine's own rule, in the document: clients and contract tests know it
                pattern=IDEMPOTENCY_KEY_PATTERN,
            ),
        ),
        # every write can be tried: it runs in full, then rolls back
        _param(
            "dry_run",
            bool,
            Query(
                False,
                description="Try the change without saving it: the answer is the real "
                "call's, with the header Dry-Run: true and the events it would publish in "
                "Dry-Run-Events (docs/dry-runs.md)",
            ),
        ),
    ]

    reverse = manager.reverse.get(name, {})
    relations = [*definition.references, *(f"{r}[:size]" for r in reverse)]
    nested_hint = ". Nest with dots (invoices.customer_record), up to 3 levels"
    expand_params = (
        [
            _param(
                "expand",
                str | None,
                Query(
                    None,
                    description="Comma-separated relations to include: "
                    + ", ".join(relations)
                    + (
                        f" (reverse relations embed one page, {EXPAND_PAGE_SIZE} by default)"
                        if reverse
                        else ""
                    )
                    + nested_hint,
                    json_schema_extra={"pattern": _expand_pattern(manager, definition)},
                ),
            )
        ]
        if relations
        else []
    )

    def expand_of(kw: dict[str, Any]) -> tuple[str, ...]:
        raw = kw.get("expand") or ""
        return tuple(part.strip() for part in raw.split(",") if part.strip())

    def reply(value: Any, kw: dict[str, Any], status_code: int = 200) -> Any:
        return _mark_dry_run(_reply(value, kw, status_code), kw)

    def _reply(value: Any, kw: dict[str, Any], status_code: int) -> Any:
        if to_read is not None:  # an older version: its shape, from the current one
            converted = JSONResponse(to_read(_dump(value)), status_code=status_code)
            record_version = getattr(value, version_field, None) if version_field else None
            if record_version is not None:
                converted.headers["ETag"] = f'"{record_version}"'
            return converted
        return _respond(
            value, status_code, version_field=version_field, response=kw.get("response")
        )

    def given(payload: Any, convert: Any) -> Any:
        """An older version's input as the current schema's input."""
        if convert is None or api_version is None:
            return payload
        return convert(payload.model_dump(exclude_unset=True))

    if definition.exposed("list"):
        filter_params = []
        for fld in definition.filterable:
            annotation = read.model_fields[fld].annotation if read else str
            # internal name, public alias: a field may be called like a parameter (actor)
            filter_params.append(
                _param(f"filter__{fld}", annotation | None, _filter_query(annotation, alias=fld))  # type: ignore[operator]
            )
            filter_params += _operator_params(fld, annotation)
        if definition.searchable:
            filter_params.append(
                _param(
                    "search",
                    str | None,
                    Query(
                        None,
                        alias="q",
                        max_length=1000,
                        description="Words that must all appear, ignoring case, in one of "
                        f"{', '.join(definition.searchable)}",
                    ),
                )
            )
        for ref in definition.references.values():
            target = registry_of(manager).get(ref.target)
            target_read = target.schemas.get("read")
            for fld in target.filterable:
                annotation = target_read.model_fields[fld].annotation if target_read else str
                filter_params.append(
                    _param(
                        f"related__{ref.name}__{fld}",
                        annotation | None,  # type: ignore[operator]
                        _filter_query(
                            annotation,
                            alias=f"{ref.name}.{fld}",
                            description=f"Filter by the related {ref.target} record's {fld}",
                        ),
                    )
                )

        async def list_endpoint(**kw: Any) -> Any:
            order = kw.pop("order_by")
            filters = _query_filters(kw)
            query = ListQuery(
                offset=kw.pop("offset"),
                limit=kw.pop("limit"),
                order_by=[o for o in (order or "").split(",") if o],
                filters=filters,
                search=kw.get("search"),
            )
            page = await manager.list(
                name,
                query,
                actor=kw.get("actor"),
                tenant=kw.get("tenant"),
                expand=expand_of(kw),
            )
            if to_read is not None:
                return JSONResponse(
                    {
                        "items": [to_read(_dump(i)) for i in page.items],
                        "total": page.total,
                        "offset": page.offset,
                        "limit": page.limit,
                    }
                )
            return _respond_page(
                {
                    "items": page.items,
                    "total": page.total,
                    "offset": page.offset,
                    "limit": page.limit,
                }
            )

        list_endpoint.cache_control = definition.cache_control  # type: ignore[attr-defined]
        router.add_api_route(
            "",
            _endpoint(
                list_endpoint,
                [
                    _param("offset", int, Query(0, ge=0, le=INT64_MAX)),
                    _param("limit", int, _limit_query(manager, definition)),
                    _param("order_by", str | None, _order_query(definition)),
                    *filter_params,
                    *expand_params,
                    *tenant_params,
                    actor_param,
                ],
                f"list_{name}",
            ),
            methods=["GET"],
            response_model=_page_model(out, read.__name__) if read else None,
            summary=_summary(docs.get("list")) or f"List {name}",
            description=docs.get("list"),
        )

        def export_query(kw: Mapping[str, Any]) -> ListQuery:
            return ListQuery(
                order_by=[o for o in (kw.get("order_by") or "").split(",") if o],
                filters=_query_filters(kw),
                search=kw.get("search"),
            )

        async def export_endpoint(**kw: Any) -> Any:
            from resource_engine.exports import export_table

            try:
                content, media_type, filename = await export_table(
                    manager,
                    name,
                    export_query(kw),
                    format=kw["format"],
                    actor=kw.get("actor"),
                    tenant=kw.get("tenant"),
                )
            except InvalidQuery as exc:
                if (
                    manager.exports is not None
                    and isinstance(exc.details, dict)
                    and ("max_rows" in exc.details)
                ):
                    exc.hint = f"Export it in the background: POST /{name}/exports."
                raise
            return Response(
                content,
                media_type=media_type,
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )

        router.add_api_route(
            "/export",
            _endpoint(
                export_endpoint,
                [
                    _param(
                        "format",
                        Literal["csv", "xlsx"],
                        Query("csv", description="csv (UTF-8, with a BOM for Excel) or xlsx"),
                    ),
                    _param("order_by", str | None, _order_query(definition)),
                    *filter_params,
                    *tenant_params,
                    actor_param,
                ],
                f"export_{name}",
            ),
            methods=["GET"],
            response_class=Response,
            responses={
                200: {
                    "content": {
                        "text/csv": {},
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {},
                    },
                    "description": "The list as a file, with the caller's permissions",
                }
            },
            summary=f"Export {name} as CSV or XLSX",
            description="The list with the same filters, sorting and permissions, as a file "
            "(at most 10 000 rows).",
        )

        if manager.exports is not None:
            exports = manager.exports

            async def export_job_endpoint(**kw: Any) -> Any:
                job = await exports.request(
                    name,
                    export_query(kw),
                    format=kw["format"],
                    actor=kw.get("actor"),
                    tenant=kw.get("tenant"),
                )
                base = kw["request"].url.path.removesuffix(f"/{name}/exports")
                return JSONResponse(
                    job.to_dict(),
                    status_code=status.HTTP_202_ACCEPTED,
                    headers={"Location": f"{base}/{exports.path}/{job.id}"},
                )

            router.add_api_route(
                "/exports",
                _endpoint(
                    export_job_endpoint,
                    [
                        _param(
                            "format",
                            Literal["csv", "xlsx"],
                            Query("csv", description="csv or xlsx"),
                        ),
                        _param("order_by", str | None, _order_query(definition)),
                        *filter_params,
                        *tenant_params,
                        actor_param,
                        _param("request", Request, inspect.Parameter.empty),
                    ],
                    f"start_export_{name}",
                ),
                methods=["POST"],
                status_code=status.HTTP_202_ACCEPTED,
                response_model=ExportJobOut,
                summary=f"Export {name} in the background",
                description="Checks the permission and the filters, then writes the file in "
                f"the background (up to {exports.max_rows} rows). Follow `Location` "
                f"(`/{exports.path}/{{id}}`) until the status is `done`, then download "
                f"`/{exports.path}/{{id}}/content`.",
            )

    if definition.exposed("get"):

        async def get_endpoint(**kw: Any) -> Any:
            result = await manager.get(
                name,
                kw["entity_id"],
                actor=kw["actor"],
                tenant=kw.get("tenant"),
                expand=expand_of(kw),
            )
            return reply(result, kw)

        get_endpoint.cache_control = definition.cache_control  # type: ignore[attr-defined]
        router.add_api_route(
            "/{entity_id}",
            _endpoint(
                get_endpoint,
                [id_param, *expand_params, *tenant_params, actor_param, response_param],
                f"get_{name}",
            ),
            methods=["GET"],
            response_model=out,
            summary=_summary(docs.get("get")) or f"Get one of {name}",
            description=docs.get("get"),
        )
        printout_routes(router, definition, manager, id_param, tenant_params, actor_param)

    if definition.exposed("create"):

        async def create_endpoint(**kw: Any) -> Any:
            result = await _write(
                manager,
                kw,
                lambda: manager.create(
                    name,
                    given(kw["payload"], api_version.from_create if api_version else None),
                    actor=kw["actor"],
                    tenant=kw.get("tenant"),
                    idempotency_key=kw.get("idempotency_key"),
                    dry_run=kw.get("dry_run", False),
                ),
            )
            return reply(result, kw, 201)

        router.add_api_route(
            "",
            _endpoint(
                create_endpoint,
                [
                    _param("payload", schemas["create"], Body(...)),
                    *tenant_params,
                    *key_params,
                    actor_param,
                    response_param,
                ],
                f"create_{name}",
            ),
            methods=["POST"],
            status_code=status.HTTP_201_CREATED,
            response_model=out,
            summary=_summary(docs.get("create")) or f"Create {name}",
            description=docs.get("create"),
        )

    if definition.exposed("update"):

        async def update_endpoint(**kw: Any) -> Any:
            result = await _write(
                manager,
                kw,
                lambda: manager.update(
                    name,
                    kw["entity_id"],
                    given(kw["payload"], api_version.from_update if api_version else None),
                    actor=kw["actor"],
                    tenant=kw.get("tenant"),
                    expected_version=parse_if_match(kw.get("if_match")),
                    idempotency_key=kw.get("idempotency_key"),
                    dry_run=kw.get("dry_run", False),
                ),
            )
            return reply(result, kw)

        router.add_api_route(
            "/{entity_id}",
            _endpoint(
                update_endpoint,
                [
                    id_param,
                    _param("payload", schemas["update"], Body(...)),
                    *tenant_params,
                    *match_params,
                    *key_params,
                    actor_param,
                    response_param,
                ],
                f"update_{name}",
            ),
            methods=["PATCH"],
            response_model=out,
            summary=_summary(docs.get("update")) or f"Update {name}",
            description=docs.get("update"),
        )

    if definition.exposed("delete"):

        async def delete_endpoint(**kw: Any) -> Response:
            await _write(
                manager,
                kw,
                lambda: manager.delete(
                    name,
                    kw["entity_id"],
                    actor=kw["actor"],
                    tenant=kw.get("tenant"),
                    expected_version=parse_if_match(kw.get("if_match")),
                    idempotency_key=kw.get("idempotency_key"),
                    dry_run=kw.get("dry_run", False),
                ),
            )
            done = Response(status_code=status.HTTP_204_NO_CONTENT)
            _mark_dry_run(done, kw)
            return done

        router.add_api_route(
            "/{entity_id}",
            _endpoint(
                delete_endpoint,
                [id_param, *tenant_params, *match_params, *key_params, actor_param],
                f"delete_{name}",
            ),
            methods=["DELETE"],
            status_code=status.HTTP_204_NO_CONTENT,
            response_class=Response,
            summary=_summary(docs.get("delete")) or f"Delete {name}",
            description=docs.get("delete"),
        )

    if definition.machine is not None and definition.expose_transitions:

        async def allowed_endpoint(entity_id: Any, actor: Any, tenant: Any = None) -> list[str]:
            return await manager.allowed_transitions(name, entity_id, actor=actor, tenant=tenant)

        router.add_api_route(
            "/{entity_id}/transitions",
            _endpoint(
                allowed_endpoint,
                [id_param, *tenant_params, actor_param],
                f"allowed_transitions_{name}",
            ),
            methods=["GET"],
            response_model=list[str],
            summary="Transitions allowed from the current state",
        )
        if manager.has_history and definition.audited:
            from resource_engine.audit import StateChange

            several = len(definition.machines) > 1
            machine_params = (
                [
                    inspect.Parameter(
                        "machine",
                        inspect.Parameter.KEYWORD_ONLY,
                        default=Query(None, description="Only this state machine"),
                        annotation=Literal[tuple(definition.machines)] | None,
                    )
                ]
                if several
                else []
            )

            async def history_endpoint(
                entity_id: Any, actor: Any, tenant: Any = None, machine: Any = None
            ) -> Any:
                return await manager.history(
                    name, entity_id, actor=actor, tenant=tenant, machine=machine
                )

            router.add_api_route(
                "/{entity_id}/history",
                _endpoint(
                    history_endpoint,
                    [id_param, *tenant_params, *machine_params, actor_param],
                    f"history_{name}",
                ),
                methods=["GET"],
                response_model=list[StateChange],
                summary="State history",
                description="The record's creation and committed transitions, oldest "
                "first, with who made them and when (from the audit trail).",
            )
        for event in definition.transitions:
            owner_machine = definition.machine_for(event)
            sm_doc = inspect.getdoc(owner_machine.machine_cls) if owner_machine else ""
            router.add_api_route(
                f"/{{entity_id}}/transitions/{event}",
                _transition_endpoint(
                    definition,
                    manager,
                    event,
                    id_param,
                    [*tenant_params, *match_params, *key_params, actor_param, response_param],
                    reply,
                ),
                methods=["POST"],
                response_model=out,
                summary=f"Transition: {event}",
                description=sm_doc or None,
            )

    for action in definition.actions.values():

        def make_action(
            action_name: str = action.name,
            schema: Any = action.input_schema,
            instance: bool = action.instance,
        ) -> Callable[..., Any]:
            async def action_endpoint(**kw: Any) -> Any:
                result = await _write(
                    manager,
                    kw,
                    lambda: manager.run_action(
                        name,
                        kw.get("entity_id"),
                        action_name,
                        kw.get("payload"),
                        actor=kw["actor"],
                        tenant=kw.get("tenant"),
                        expected_version=parse_if_match(kw.get("if_match")),
                        idempotency_key=kw.get("idempotency_key"),
                        dry_run=kw.get("dry_run", False),
                    ),
                )
                return reply(result, kw)

            params = [id_param] if instance else []
            if schema is not None:
                params.append(_param("payload", schema, Body(...)))
            params += [
                *tenant_params,
                *(match_params if instance else []),
                *key_params,
                actor_param,
            ]
            params.append(response_param)
            return _endpoint(action_endpoint, params, f"{name}_{action_name}")

        path = (
            f"/{{entity_id}}/actions/{action.name}"
            if action.instance
            else f"/actions/{action.name}"
        )
        response_model = action.output_schema or (out if action.returns_record else None)
        router.add_api_route(
            path,
            make_action(),
            methods=["POST"],
            response_model=response_model,
            summary=_summary(action.description) or f"Action: {action.name}",
            description=action.description,
        )

    for relation, related in reverse.items():  # a reverse reference or a link
        router.add_api_route(
            f"/{{entity_id}}/{relation}",
            _related_endpoint(manager, definition, relation, related, id_param, actor_param),
            methods=["GET"],
            response_model=_page_model(owner_read)
            if (owner_read := manager.registry.get(related.owner).schemas.get("read"))
            else None,
            summary=f"{related.owner} of one {name} record",
            description=(
                f"The {related.owner} records whose {related.field} is this {name} record"
                if related.field
                else f"The {related.owner} records linked to this {name} record through "
                f"{getattr(related, 'join', '')}"
            )
            + f", paged, with the caller's list permissions on {related.owner}.",
        )

    add_owner_document_routes(router, definition, manager, actor_dependency)
    if deprecation is not None:  # the sunset, for clients and the contract check
        for route in router.routes:
            extra = dict(getattr(route, "openapi_extra", None) or {})
            extra["x-deprecation"] = deprecation.to_dict()
            route.openapi_extra = extra  # type: ignore[attr-defined]
            if hasattr(route, "description"):
                text = route.description or ""
                route.description = (
                    f"{deprecation.notice()}\n\n{text}" if text else deprecation.notice()
                )
    return router


def _related_endpoint(
    manager: ResourceManager,
    definition: ResourceDefinition,
    relation: str,
    ref: Any,
    id_param: inspect.Parameter,
    actor_param: inspect.Parameter,
) -> Callable[..., Any]:
    owner = manager.registry.get(ref.owner)
    owner_read = owner.schemas.get("read")
    params = [
        id_param,
        _param("offset", int, Query(0, ge=0, le=INT64_MAX)),
        _param("limit", int, _limit_query(manager, owner)),
        _param("order_by", str | None, _order_query(owner)),
    ]
    for fld in owner.filterable:
        if fld == ref.field:
            continue
        annotation = owner_read.model_fields[fld].annotation if owner_read else str
        params.append(
            _param(
                f"filter__{fld}",
                annotation | None,  # type: ignore[operator]
                _filter_query(annotation, alias=fld),
            )
        )
    if owner.references:
        params.append(
            _param(
                "expand",
                str | None,
                Query(
                    None,
                    description="Relations of the listed records to include",
                    json_schema_extra={"pattern": _expand_pattern(manager, owner)},
                ),
            )
        )
    if definition.tenant_field:
        params.append(_param("tenant", str | None, Query(None)))
    params.append(actor_param)

    async def related_endpoint(**kw: Any) -> Any:
        order = kw.pop("order_by")
        query = ListQuery(
            offset=kw.pop("offset"),
            limit=kw.pop("limit"),
            order_by=[o for o in (order or "").split(",") if o],
            filters={
                k.removeprefix("filter__"): v
                for k, v in kw.items()
                if k.startswith("filter__") and v is not None
            },
        )
        expand = tuple(p.strip() for p in (kw.get("expand") or "").split(",") if p.strip())
        page = await manager.list_related(
            definition.name,
            kw["entity_id"],
            relation,
            query,
            actor=kw.get("actor"),
            tenant=kw.get("tenant"),
            expand=expand,
        )
        return _respond_page(
            {"items": page.items, "total": page.total, "offset": page.offset, "limit": page.limit}
        )

    return _endpoint(related_endpoint, params, f"{definition.name}_{relation}")


def _transition_endpoint(
    definition: ResourceDefinition,
    manager: ResourceManager,
    event: str,
    id_param: inspect.Parameter,
    tail: list[inspect.Parameter],
    reply: Callable[[Any, dict[str, Any]], Any] | None = None,
) -> Callable[..., Any]:
    schema = definition.transition_schemas.get(event)

    async def transition_endpoint(**kw: Any) -> Any:
        result = await _write(
            manager,
            kw,
            lambda: manager.transition(
                definition.name,
                kw["entity_id"],
                event,
                kw.get("payload"),
                actor=kw["actor"],
                tenant=kw.get("tenant"),
                expected_version=parse_if_match(kw.get("if_match")),
                idempotency_key=kw.get("idempotency_key"),
                dry_run=kw.get("dry_run", False),
            ),
        )
        if reply is not None:
            return reply(result, kw)
        return _mark_dry_run(
            _respond(result, version_field=definition.version_field, response=kw.get("response")),
            kw,
        )

    params = [id_param]
    if schema is not None:
        params.append(_param("payload", schema, Body(...)))
    params += tail
    return _endpoint(transition_endpoint, params, f"{definition.name}_{event}")


def build_router(
    registry: ResourceRegistry,
    manager: ResourceManager,
    *,
    prefix: str = "",
    actor_dependency: ActorDependency = _no_actor,
    redirect_downloads: bool = False,
    version: str | None = None,
    current: bool = True,
    deprecation: Deprecation | None = None,
) -> APIRouter:
    """Routes for every registered resource (and document downloads, if enabled).

    ``redirect_downloads`` answers downloads with a 307 to a presigned URL instead
    of streaming the content through the API.

    ``version``: the API version these routes serve. An older one (``current``
    false) uses each resource's ``api_versions[version]`` where it has one;
    ``deprecation`` deprecates the whole version.
    """
    router = APIRouter(prefix=prefix)
    if getattr(manager.authorizer, "catalog", None) is not None:
        from resource_engine_fastapi.authz import build_authz_router

        router.include_router(build_authz_router(manager, actor_dependency=actor_dependency))
    if manager.exports is not None and current:
        router.include_router(
            build_export_router(
                manager, actor_dependency=actor_dependency, redirect_downloads=redirect_downloads
            )
        )
    if manager.documents is not None:
        router.include_router(
            build_document_content_router(
                manager, actor_dependency=actor_dependency, redirect_downloads=redirect_downloads
            )
        )
    for definition in registry:
        api = (
            definition.resource_cls.api_versions.get(version)
            if version is not None and not current
            else None
        )
        router.include_router(
            build_resource_router(
                definition,
                manager,
                actor_dependency=actor_dependency,
                api_version=api,
                deprecation=(api.deprecation if api else None) or deprecation,
            )
        )
    return router


def mount_resources(
    app: FastAPI,
    registry: ResourceRegistry,
    manager: ResourceManager,
    *,
    prefix: str = "",
    actor_dependency: ActorDependency = _no_actor,
    redirect_downloads: bool = False,
    access_log: bool = False,
    http_cache: bool = True,
    versions: Sequence[str] = (),
    deprecated: Mapping[str, Deprecation] | None = None,
    security: SecurityConfig | None = None,
) -> None:
    """Include every registered resource in ``app`` and install error handlers.
    ``access_log`` adds the access log and request ids (``install_access_log``);
    ``http_cache`` the ETag / 304 handling of ``GET`` (docs/caching.md).

    ``versions`` (``["v1", "v2"]``, oldest first) serves each under its own
    prefix (``/v1/...``); the last is the current one, and older ones use the
    resources' ``api_versions``. ``deprecated`` deprecates whole versions.
    Deprecated routes answer with ``Deprecation``, ``Sunset`` and ``Link``
    headers (docs/versioning.md).

    ``security`` applies a ``SecurityConfig`` to every HTTP answer of ``app``:
    security headers, CORS, body, URL and time limits (``install_security``,
    docs/security.md). Without it nothing changes.

    ``app.state.manager`` is ``manager`` unless the app set its own (contract
    tests set provider states up through it)."""
    if getattr(app.state, "manager", None) is None:
        app.state.manager = manager
    deprecated = dict(deprecated or {})
    unknown = sorted(set(deprecated) - set(versions))
    if unknown:
        from resource_engine.errors import ConfigurationError

        raise ConfigurationError(
            f"Deprecated API versions {unknown} are not served",
            hint=f"Served versions: {list(versions)}",
            doc="docs/versioning.md",
        )
    notices: dict[str, Deprecation] = {}
    for index, version in enumerate(versions or [None]):
        current = index == len(versions) - 1 if versions else True
        version_prefix = f"{prefix}/{version}" if version else prefix
        whole = deprecated.get(version) if version else None
        app.include_router(
            build_router(
                registry,
                manager,
                prefix=version_prefix,
                actor_dependency=actor_dependency,
                redirect_downloads=redirect_downloads,
                version=version,
                current=current,
                deprecation=whole,
            )
        )
        for definition in registry:
            api = (
                definition.resource_cls.api_versions.get(version)
                if not current and version is not None
                else None
            )
            notice = (
                (api.deprecation if api else None) or whole or definition.resource_cls.deprecation
            )
            if notice is not None:
                notices[f"{version_prefix}/{definition.name}"] = notice
    if notices:
        from resource_engine_fastapi.versioning import DeprecationMiddleware

        app.add_middleware(DeprecationMiddleware, notices=notices)
    install_exception_handlers(app)
    if http_cache:
        from resource_engine_fastapi.caching import ConditionalGetMiddleware

        app.add_middleware(ConditionalGetMiddleware)
    if security is not None:  # outside the error handlers, so errors get its headers
        from resource_engine_fastapi.security import install_security

        install_security(app, security)
    if access_log:  # outermost: it logs the security middleware's refusals too
        from resource_engine_fastapi.access import install_access_log

        install_access_log(app)
