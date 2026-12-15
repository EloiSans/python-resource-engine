"""Format-independent functional documentation model."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from resource_engine_devtools.documentation.docstrings import DocText


@dataclass
class FieldDoc:
    """A field of a schema, as documented."""

    name: str
    type: str
    required: bool
    description: str | None = None
    #: The default when the field is left out, as JSON (``None``: no default).
    default: Any = None
    #: What the value must meet: ``{"ge": 0, "max_length": 20, "pattern": "^A"}``.
    constraints: dict[str, Any] = field(default_factory=dict)


@dataclass
class SchemaDoc:
    """A schema of a resource (create, update, read, an action's input...), as documented."""

    name: str
    role: str
    fields: list[FieldDoc]
    doc: DocText


@dataclass
class HookDoc:
    """A hook of a resource, as documented."""

    point: str
    name: str
    qualname: str
    external_effect: bool
    doc: DocText
    source: str | None = None  # path:line, relative to the project


@dataclass
class OperationDoc:
    """An operation of a resource (CRUD, transition or action), as documented."""

    name: str
    kind: str  # crud | transition | action
    method: str
    path: str
    doc: DocText
    input_schema: str | None = None
    output_schema: str | None = None


@dataclass
class StateDoc:
    """A state of a state machine, as documented."""

    id: str
    name: str
    initial: bool
    final: bool
    description: str | None


@dataclass
class TransitionDoc:
    """A transition of a state machine, as documented."""

    event: str
    source: str
    target: str
    description: str | None


@dataclass
class TimerDoc:
    """A timed transition (``Resource.timers``)."""

    event: str
    after: str
    since: str
    states: list[str]
    description: str | None = None


@dataclass
class FollowUpDoc:
    """A follow-up transition (``Resource.then``): ``event`` runs after the event
    ``after``, or on entering ``entered`` (``"machine:state"``)."""

    event: str
    after: str | None = None
    entered: str | None = None
    description: str | None = None


@dataclass
class StateMachineDoc:
    """A resource's state machine, as documented."""

    name: str
    qualname: str
    state_field: str
    doc: DocText
    states: list[StateDoc]
    transitions: list[TransitionDoc]
    timers: list[TimerDoc] = field(default_factory=list)
    follow_ups: list[FollowUpDoc] = field(default_factory=list)
    since_field: str | None = None
    machine: str = ""  # its name on the resource (Resource.machines)
    source: str | None = None


@dataclass
class ActionDoc:
    """An action of a resource, as documented."""

    name: str
    qualname: str
    instance: bool
    doc: DocText
    input_schema: str | None
    output_schema: str | None
    source: str | None = None


@dataclass
class ReferenceDoc:
    """A reference to another resource (``Resource.references``)."""

    name: str
    field: str
    resource: str
    on_delete: str
    description: str | None = None
    related_name: str | None = None


@dataclass
class ReactionDoc:
    """An event a process reacts to (``Process.reacts``)."""

    event: str
    when: str
    key: str
    start: bool
    handler: str
    description: str | None = None


@dataclass
class EventDoc:
    """A domain event the resource declares (``Resource.events``)."""

    name: str
    qualname: str
    doc: DocText
    fields: list[FieldDoc]
    source: str | None = None


@dataclass
class SlotDoc:
    """A document slot of a resource, as documented."""

    name: str
    description: str | None
    content_types: list[str]
    max_bytes: int
    extensions: list[str]
    multiple: bool
    upload: str
    required_for: list[str]
    processing: bool


@dataclass
class EmailUseDoc:
    """An email a hook or action of the resource requests."""

    template: str | None  # None: computed at runtime
    point: str  # hook point, or action:<name>
    function: str
    locale: str | None
    to: str  # the recipients as written in the code


@dataclass
class EmailVariantDoc:
    """A template set rendered for one locale, variables as placeholders."""

    locale: str | None  # None: the unlocalised (fallback) templates
    subject: str | None
    text: str | None
    html: str | None


@dataclass
class EmailTemplateDoc:
    """An email template, the resources that send it and its locale variants."""

    template: str
    used_by: list[str]  # "<resource> <point>"
    variants: list[EmailVariantDoc] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # files the requests need


@dataclass
class PrintoutDoc:
    """A document the resource renders on request (``Resource.printouts``)."""

    name: str
    template: str
    formats: list[str]
    description: str | None


@dataclass
class DocumentUseDoc:
    """A document a hook or action generates and attaches (``DocumentGenerator.attach``)."""

    template: str | None  # None: computed at runtime
    slot: str | None
    point: str  # hook point, or action:<name>
    function: str
    format: str | None


@dataclass
class DocumentVariantDoc:
    """A document template rendered for one locale, variables as placeholders."""

    locale: str | None  # None: the unlocalised (fallback) template
    html: str | None
    text: str | None  # the Markdown or text template


@dataclass
class DocumentTemplateDoc:
    """A document template, the resources that render it and its locale variants."""

    template: str
    used_by: list[str]  # "<resource> printout <name>" / "<resource> <point>"
    variants: list[DocumentVariantDoc] = field(default_factory=list)


@dataclass
class ResourceDoc:
    """Everything documented about one resource."""

    name: str
    qualname: str
    module: str
    model: str
    doc: DocText
    operations: list[OperationDoc]
    schemas: list[SchemaDoc]
    hooks: list[HookDoc]
    actions: list[ActionDoc]
    state_machines: list[StateMachineDoc]
    filterable: list[str] = field(default_factory=list)
    sortable: list[str] = field(default_factory=list)
    documents: list[SlotDoc] = field(default_factory=list)
    restricted_fields: list[str] = field(default_factory=list)
    tenant_field: str | None = None
    owner_field: str | None = None
    version_field: str | None = None
    require_version: bool = False
    audit: bool = True
    audit_reads: bool = False
    audit_exclude: list[str] = field(default_factory=list)
    events: list[EventDoc] = field(default_factory=list)
    references: list[ReferenceDoc] = field(default_factory=list)
    referenced_by: list[ReferenceDoc] = field(default_factory=list)
    #: Many-to-many relations: ``name`` lists ``resource`` through the join ``field``.
    links: list[ReferenceDoc] = field(default_factory=list)
    #: For process managers: the correlation field and the events they react to.
    correlation: str | None = None
    reacts: list[ReactionDoc] = field(default_factory=list)
    #: Polymorphic resources: a base's discriminator and subtypes (by identity),
    #: or the base a subtype extends and its identity.
    discriminator: str | None = None
    subtypes: dict[str, str] = field(default_factory=dict)
    extends: str | None = None
    identity: str | None = None
    #: View resources: "custom", or the source of an aggregate, its groups and values.
    view: str | None = None
    view_group_by: list[str] = field(default_factory=list)
    view_values: dict[str, str] = field(default_factory=dict)
    emails: list[EmailUseDoc] = field(default_factory=list)
    printouts: list[PrintoutDoc] = field(default_factory=list)
    generated: list[DocumentUseDoc] = field(default_factory=list)
    source: str | None = None  # path:line of the declaration, relative to the project

    @property
    def area(self) -> str | None:
        """The business area of its docstring (``Business area:``), if any."""
        text = (self.doc.sections.get("business_area") or "").strip()
        return text.splitlines()[0].strip() if text else None


@dataclass
class SystemRoleDoc:
    """A system role, as documented."""

    name: str
    description: str | None
    grants: list[str]
    actions: list[str]  # catalogue actions the grants cover


@dataclass
class NodeDoc:
    """A node of the dependency graph.

    Attributes:
        id: ``<kind>:<name>`` (``resource:invoices``, ``event:InvoiceApproved``).
        kind: ``resource``, ``event``, ``consumer``, ``email`` or ``document``.
        name: The resource, event, consumer or template name.
        role: For resources: ``view``, ``process``, ``link`` or ``None``.
    """

    id: str
    kind: str
    name: str
    role: str | None = None


@dataclass
class EdgeDoc:
    """An edge of the dependency graph: ``source`` uses or feeds ``target``.

    Attributes:
        kind: ``references``, ``links``, ``view_of``, ``extends``, ``access``,
            ``publishes``, ``reacts``, ``consumes``, ``emails``, ``documents``,
            ``reads`` or ``writes``.
        label: The field, hook point or operation (``customer_id, restrict``).
        origin: ``declared``, or ``code`` when read from hooks, actions and handlers.
    """

    source: str
    target: str
    kind: str
    label: str = ""
    origin: str = "declared"


@dataclass
class DependencyGraph:
    """How resources, events, consumers and templates depend on each other
    (docs/dependencies.md)."""

    nodes: list[NodeDoc] = field(default_factory=list)
    edges: list[EdgeDoc] = field(default_factory=list)

    def node(self, node_id: str) -> NodeDoc | None:
        """The node with that id."""
        return next((n for n in self.nodes if n.id == node_id), None)

    def uses(self, resource: str) -> list[EdgeDoc]:
        """What ``resource`` depends on: its own edges, and for a process or
        consumer, the publishers of the events it reacts to."""
        me = f"resource:{resource}"
        out = [e for e in self.edges if e.source == me]
        for edge in self.edges:
            if edge.target == me and edge.kind == "reacts":
                out += [
                    EdgeDoc(me, p.source, "reacts", self._name(edge.source), p.origin)
                    for p in self.edges
                    if p.target == edge.source and p.kind == "publishes"
                ]
        return out

    def used_by(self, resource: str) -> list[EdgeDoc]:
        """What depends on ``resource``: edges into it, and the processes and
        consumers of the events it publishes."""
        me = f"resource:{resource}"
        out = [e for e in self.edges if e.target == me and e.kind != "reacts"]
        for edge in self.edges:
            if edge.source == me and edge.kind == "publishes":
                out += [
                    EdgeDoc(r.target, me, r.kind, self._name(edge.target), r.origin)
                    for r in self.edges
                    if r.source == edge.target and r.kind in ("reacts", "consumes")
                ]
        return out

    def _name(self, node_id: str) -> str:
        node = self.node(node_id)
        return node.name if node is not None else node_id.partition(":")[2]

    def only(self, kinds: Iterable[str]) -> DependencyGraph:
        """The edges of these kinds, and the nodes they join."""
        wanted = set(kinds)
        edges = [e for e in self.edges if e.kind in wanted]
        ids = {e.source for e in edges} | {e.target for e in edges}
        return DependencyGraph([n for n in self.nodes if n.id in ids], edges)

    def around(self, name: str, depth: int = 1) -> DependencyGraph:
        """The part of the graph within ``depth`` steps of a resource (or any
        node id). Reaching an event costs no step, so a process that reacts to
        a resource's event is one step away."""
        start = name if ":" in name else f"resource:{name}"
        if self.node(start) is None:
            return DependencyGraph()
        reached = {start: 0}
        frontier = [start]
        while frontier:
            current = frontier.pop(0)
            for edge in self.edges:
                if current not in (edge.source, edge.target):
                    continue
                other = edge.target if edge.source == current else edge.source
                cost = 0 if other.startswith("event:") else 1  # leaving it costs one
                steps = reached[current] + cost
                if steps <= depth and steps < reached.get(other, depth + 1):
                    reached[other] = steps
                    frontier.append(other)
        return DependencyGraph(
            [n for n in self.nodes if n.id in reached],
            [e for e in self.edges if e.source in reached and e.target in reached],
        )


@dataclass
class JobDoc:
    """A job or service of the worker (``[tool.resource-engine] worker``)."""

    name: str
    kind: str  # job | service
    runs: str  # the class (or function) it runs: TimerJob, ProcessFeed...
    single: bool = False
    every: str | None = None  # "1min", "5s"
    at: str | None = None  # "03:00, 15:00"
    cron: str | None = None  # "0 7 * * mon-fri"
    timezone: str | None = None
    description: str | None = None


@dataclass
class IntegrationDoc:
    """A call to another system, read from a hook or an action's code."""

    resource: str
    point: str  # the hook point, or action:<name>
    function: str  # the hook or action that leads to it
    target: str  # the client module (httpx, boto3...) or the @external_effect function
    marked: bool  # True: an @external_effect function
    source: str | None = None
    description: str | None = None  # what the hook or action does (its summary)
    #: The other system, as ``@external_effect("…")`` names it.
    system: str | None = None


@dataclass
class AccessDoc:
    """A seed policy that grants (or denies) access through related records.

    Attributes:
        policy: The policy's name.
        effect: ``allow`` or ``deny``.
        who: Who it applies to: ``roles``, ``groups``, ``users`` and ``everyone``.
        resources: The resources it protects (of the actions it matches).
        actions: The actions it matches.
        related: The related resources, outermost first, with their ``on`` pairs.
        unindexed: ``on`` columns of related resources without an index
            (``project_members(project_id)``), when the tables are known.
    """

    policy: str
    effect: str
    who: dict[str, Any]
    resources: list[str]
    actions: list[str]
    related: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    unindexed: list[str] = field(default_factory=list)


@dataclass
class ConsumedTypeDoc:
    """A message type a consumer receives from another system.

    Attributes:
        type: Its real name, as the other system sends it (``vendor/orders/updated``).
        doc: What it is: ``register(description=...)``, else the handler's
            docstring, else the payload model's (``EventRouter.description_of``).
        handlers: The handlers, ``module.function``.
        fields: The payload's top-level fields (empty when untyped).
        schema: The payload model's JSON schema (``None`` when untyped).
        schema_version: The version the handlers are written for (``None``: any).
        sources: ``path:line`` of each handler, relative to the project.
    """

    type: str
    doc: DocText
    handlers: list[str] = field(default_factory=list)
    fields: list[FieldDoc] = field(default_factory=list)
    schema: dict[str, Any] | None = None
    schema_version: str | None = None
    sources: list[str | None] = field(default_factory=list)


@dataclass
class ConsumerDoc:
    """A consumer of messages from other systems: an ``EventRouter``."""

    name: str
    description: str | None = None
    types: list[ConsumedTypeDoc] = field(default_factory=list)


@dataclass
class DocumentationModel:
    """The documentation of a whole application: resources, actions, roles, events and templates."""

    resources: list[ResourceDoc]
    engine_version: str
    actions: list[str] = field(default_factory=list)
    system_roles: list[SystemRoleDoc] = field(default_factory=list)
    audit_resource: str | None = None
    emails: list[EmailTemplateDoc] = field(default_factory=list)
    documents: list[DocumentTemplateDoc] = field(default_factory=list)
    dependencies: DependencyGraph = field(default_factory=DependencyGraph)
    jobs: list[JobDoc] = field(default_factory=list)
    integrations: list[IntegrationDoc] = field(default_factory=list)
    #: the consumers of messages from other systems (``EventRouter``)
    consumers: list[ConsumerDoc] = field(default_factory=list)
    #: seed policies that give access through related records
    access: list[AccessDoc] = field(default_factory=list)
    #: links to the code: ``https://host/repo/blob/main/{path}#L{line}``
    source_url: str | None = None
    #: the application's name and what it is for, on the home page
    title: str | None = None
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """The model as JSON-ready data."""
        return asdict(self)


def _first_machine(self: ResourceDoc) -> StateMachineDoc | None:
    """The first (or only) state machine."""
    return self.state_machines[0] if self.state_machines else None


ResourceDoc.state_machine = property(_first_machine)  # type: ignore[attr-defined]
