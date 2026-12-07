"""Grouped settings of a ``Resource``: one value per concern instead of a flat
list of class attributes.

```python
class InvoiceResource(Resource):
    listing = Listing(filterable=["status"], sortable=["id", "amount"])
    access = Access(tenant_field="org_id", restricted_fields=["notes"])
    concurrency = Versioned("version")
    caching = Cached(ttl=30)
    audit = Audited(reads=True)
```

Each group is optional; leaving it out keeps the defaults.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Listing:
    """How ``list`` may be filtered, sorted and paged.

    Attributes:
        filterable: Fields accepted as filters (``?status=draft``).
        sortable: Fields accepted in ``sort`` (``-amount``).
        max_page_size: Upper bound for a page.
        searchable: Text fields ``search`` looks in (``?q=ana``): a record
            matches when every word appears, ignoring case, in one of them.
        full_text: Search with the manager's ``SearchEngine`` instead: whole
            words, the best matches first, and an index instead of a scan of
            the table (docs/search.md).
    """

    filterable: Sequence[str] = ()
    sortable: Sequence[str] = ()
    max_page_size: int = 100
    searchable: Sequence[str] = ()
    full_text: bool = False


@dataclass(frozen=True)
class Access:
    """Who may see what, beyond the policies (see docs/permissions.md).

    Attributes:
        tenant_field: Entity attribute holding the tenant: every operation is
            confined to the caller's tenant (docs/tenancy.md).
        restricted_fields: Fields read or written only with an explicit grant
            (``<resource>:read:<field>`` / ``<resource>:write:<field>``).
        wildcards: ``False`` for sensitive resources: wildcard grants
            (``*:list``) don't match their actions, only explicit ones.
        owner_field: Entity attribute holding who the record belongs to. The
            engine sets it to the caller's id on create; everyone may read it,
            and writing it (choosing another owner, handing a record over)
            needs an explicit ``<resource>:write:<field>`` grant. Policies
            compare it with ``subject.id`` for "only their own records".
    """

    tenant_field: str | None = None
    restricted_fields: Sequence[str] = ()
    wildcards: bool = True
    owner_field: str | None = None


@dataclass(frozen=True)
class Versioned:
    """Optimistic concurrency (docs/concurrency.md): writes check the version
    the client saw and bump it.

    Attributes:
        field: Integer attribute holding the version.
        required: Refuse writes that send no version (RE-E106).
    """

    field: str = "version"
    required: bool = False


@dataclass(frozen=True)
class Cached:
    """Caching of records and answers (docs/caching.md).

    Attributes:
        ttl: Seconds the manager's cache keeps records read by id; ``None``
            doesn't cache them.
        control: ``Cache-Control`` of the HTTP ``GET`` answers; the default
            lets clients store answers but revalidate them.
    """

    ttl: float | None = None
    control: str | None = None


@dataclass(frozen=True)
class Audited:
    """What the audit trail records beyond writes (docs/audit.md).
    ``audit = False`` leaves the resource out of it.

    Attributes:
        reads: Also audit ``get`` and ``list``.
        exclude: Fields recorded as changed without their values (restricted
            fields always are).
    """

    reads: bool = False
    exclude: Sequence[str] = ()


@dataclass(frozen=True, init=False)
class Translatable:
    """Fields holding one text per language (``{locale: text}``), read and
    written in the request's language (docs/i18n.md). ``translatable = ["name"]``
    is the short form when the default language is the application's.

    Attributes:
        fields: The translatable fields.
        default_locale: Their language when the request names none.
    """

    fields: tuple[str, ...]
    default_locale: str | None

    def __init__(self, *fields: str, default_locale: str | None = None) -> None:
        object.__setattr__(self, "fields", fields)
        object.__setattr__(self, "default_locale", default_locale)


@dataclass(frozen=True)
class Internal:
    """What only code runs (the manager, processes, jobs): entry adapters (HTTP,
    GraphQL, MCP) don't offer it. ``internal = ["create"]`` is the short form
    for operations only.

    Attributes:
        operations: Enabled CRUD operations kept internal.
        transitions: Keep every transition internal too.
    """

    operations: Sequence[str] = ()
    transitions: bool = False


@dataclass(frozen=True)
class Subtype:
    """On a subtype of a polymorphic resource (docs/polymorphism.md): its base,
    and its value in the base's discriminator (default: the subtype's name).
    ``extends = RequestResource`` is the short form.
    """

    base: Any
    identity: str | None = None


#: Flat settings that moved into a group, with where they went.
MOVED = {
    "filterable": "listing = Listing(filterable=[...])",
    "sortable": "listing = Listing(sortable=[...])",
    "max_page_size": "listing = Listing(max_page_size=...)",
    "tenant_field": 'access = Access(tenant_field="...")',
    "restricted_fields": "access = Access(restricted_fields=[...])",
    "authz_wildcards": "access = Access(wildcards=False)",
    "version_field": 'concurrency = Versioned("...")',
    "require_version": 'concurrency = Versioned("...", required=True)',
    "cache_ttl": "caching = Cached(ttl=...)",
    "cache_control": 'caching = Cached(control="...")',
    "audit_reads": "audit = Audited(reads=True)",
    "audit_exclude": "audit = Audited(exclude=[...])",
    "state_field": 'state_machine = Machine(<StateMachine>, field="...")',
    "state_since_field": 'state_machine = Machine(<StateMachine>, since_field="...")',
    "link_names": 'link = Link("...", "...", names={...})',
    "default_locale": 'translatable = Translatable("...", default_locale="...")',
    "internal_operations": "internal = [...] (or Internal(operations=[...]))",
    "expose_transitions": "internal = Internal(transitions=True)",
    "identity": 'extends = Subtype(<BaseResource>, identity="...")',
}
