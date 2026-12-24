"""What changes between engine versions, and how an application follows
(docs/upgrading.md).

Each rule belongs to a distribution and to the release that made the change.
A rule of a change not released yet has ``version=UNRELEASED``: on release,
set it to the version (docs/releasing.md), as the changelog's heading.

- :class:`Moved`: a module or a name moved or was renamed. ``--fix`` rewrites
  the imports.
- :class:`KeywordRenamed`: a keyword argument was renamed. ``--fix`` renames
  it in the calls.
- :class:`Review`: a change of behaviour. Nothing to rewrite; the report
  shows where the application may be affected, for someone to check.
"""

from __future__ import annotations

import importlib
import inspect
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from resource_engine_devtools.upgrade.project import Location, Project

#: the version of a rule whose change isn't released yet
UNRELEASED = "unreleased"
DOCS = "https://eloisans.github.io/python-resource-engine/"


@dataclass(frozen=True)
class Rule:
    """A change an application may have to follow."""

    id: str  # short and stable: "transition-order"
    package: str  # the distribution: "resource-engine"
    version: str  # the release that made the change, or UNRELEASED
    summary: str  # what changed and what to do, in one or two sentences
    doc: str = ""  # a page of the documentation: "lifecycle.html#..."

    @property
    def fixable(self) -> bool:
        """Whether ``--fix`` rewrites the code."""
        return False

    @property
    def link(self) -> str:
        """The documentation's address, if the rule has one."""
        return DOCS + self.doc if self.doc else ""


@dataclass(frozen=True)
class Moved(Rule):
    """``old`` moved to ``new``: ``"pkg.module"`` or ``"pkg.module:Name"``."""

    old: str = ""
    new: str = ""

    @property
    def fixable(self) -> bool:
        """Imports are rewritten."""
        return True


@dataclass(frozen=True)
class KeywordRenamed(Rule):
    """A keyword argument of ``target`` (``"pkg.module:Name"``) was renamed."""

    target: str = ""
    old: str = ""
    new: str = ""

    @property
    def fixable(self) -> bool:
        """Calls are rewritten."""
        return True


@dataclass(frozen=True)
class Review(Rule):
    """A change of behaviour: ``uses`` names what the application may rely on
    (``"pkg.module:Name"``, found in its imports), and ``detect`` finds the
    rest, from the code or the registry."""

    uses: tuple[str, ...] = ()
    detect: Callable[[Project], Iterable[Location]] | None = field(default=None, compare=False)


def _before_transition_hooks(project: Project) -> Iterable[Location]:
    """Hooks that run before a transition: their errors no longer hide RE-E201."""
    from resource_engine_devtools.upgrade.project import Location

    if project.registry is None:
        return
    from resource_engine_devtools.documentation import introspect

    for resource in introspect(project.registry).resources:
        if resource.module.startswith("resource_engine."):
            continue
        for hook in resource.hooks:
            if not hook.point.startswith("before_transition"):
                continue
            where = _source_of(hook.qualname)
            text = f"{resource.name}: {hook.point} hook {hook.name}"
            yield Location(where[0], where[1], text) if where else Location(None, None, text)


def _api_keys(project: Project) -> Iterable[Location]:
    """The application registers API keys: their SQL table gained columns."""
    from resource_engine_devtools.upgrade.project import Location

    if project.registry is None:
        return
    names = {d.name for d in project.registry}
    if "authz_api_keys" in names:
        yield Location(None, None, "authz_api_keys is registered (registry.register_api_keys)")


def _document_slots(project: Project) -> Iterable[Location]:
    """Resources with document slots: their upload operations are per slot."""
    from resource_engine_devtools.upgrade.project import Location

    if project.registry is None:
        return
    from resource_engine_devtools.documentation import introspect

    for resource in introspect(project.registry).resources:
        if resource.module.startswith("resource_engine.") or not resource.documents:
            continue
        slots = ", ".join(slot.name for slot in resource.documents)
        yield Location(None, None, f"{resource.name}: document slots {slots}")


def _source_of(qualname: str) -> tuple[str, int] | None:
    module, _, name = qualname.rpartition(".")
    try:
        target: Any = getattr(importlib.import_module(module), name)
        target = inspect.unwrap(target)
        file = inspect.getsourcefile(target)
        line = inspect.getsourcelines(target)[1]
    except (ImportError, AttributeError, OSError, TypeError):
        return None
    return (file, line) if file else None


RULES: list[Rule] = [
    Review(
        id="transition-order",
        package="resource-engine",
        version="0.1.4",
        summary=(
            "A transition the record's state doesn't have is refused with "
            "TransitionNotAllowed (RE-E201) before the before_transition hooks run. "
            "A hook that refused such a transition with its own error no longer runs "
            "for it: clients get RE-E201 instead. Check that nothing relies on the "
            "hook's error."
        ),
        doc="lifecycle.html",
        detect=_before_transition_hooks,
    ),
    Review(
        id="api-keys-columns",
        package="resource-engine-sqlalchemy",
        version="0.2.0",
        summary=(
            "The API keys table (api_keys_table) has new columns: scopes, allowed_networks, "
            "rate_limit, previous_secret_hash, previous_valid_until and status_changed_at. "
            "Add them with a migration before deploying, or reading keys fails."
        ),
        doc="api-keys.html",
        detect=_api_keys,
    ),
    Review(
        id="request-validation-errors",
        package="resource-engine-fastapi",
        version="0.2.0",
        summary=(
            "FastAPI's own validation errors (body, path, query) answer like the engine's: "
            '422 {"error": {"code": "RE-E101", "details": [...]}} instead of {"detail": [...]}. '
            "Clients that read detail on a 422 read error.details instead."
        ),
        doc="errors.html",
        uses=(
            "resource_engine_fastapi:mount_resources",
            "resource_engine_fastapi:install_exception_handlers",
        ),
    ),
    Review(
        id="per-slot-uploads",
        package="resource-engine-fastapi",
        version="0.3.0",
        summary=(
            "Document uploads have one OpenAPI operation per slot, with operation ids such as "
            "invoices_attach_signed_pdf instead of one {slot} operation; the URLs are the same. "
            "Regenerate API clients. An unknown slot answers 404 (RE-E601) and an upload kind "
            "the slot doesn't take 405 (RE-E003), where both were 422."
        ),
        doc="documents.html",
        detect=_document_slots,
    ),
]
