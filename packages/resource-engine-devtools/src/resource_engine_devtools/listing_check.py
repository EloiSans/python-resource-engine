"""``resource-engine check`` RE-C012: list filters and sorts without an index.

``Listing(filterable=, sortable=)`` says which fields ``list`` accepts; the
engine creates no index for them (the application owns its tables). A field
with no index makes every list that filters or sorts by it scan the table.
Tenant-scoped resources filter every list by the tenant too, so the tenant
column counts as filtered, and an index may lead with it.

Needs ``[tool.resource-engine] metadata`` (the application's SQLAlchemy
``MetaData``); resources without a table there (other stores) are skipped.
"""

from __future__ import annotations

import inspect
from typing import Any

from resource_engine import ResourceRegistry

from resource_engine_devtools.check import Violation
from resource_engine_devtools.related_check import indexed


def _where(cls: type) -> tuple[str, int]:
    """The file and line of the resource class (``("?", 0)`` when unknown)."""
    try:
        return inspect.getsourcefile(cls) or "?", inspect.getsourcelines(cls)[1]
    except (OSError, TypeError):
        return "?", 0


def check_listing(registry: ResourceRegistry, metadata: Any) -> list[Violation]:
    """RE-C012: fields a resource's lists filter or sort by that no index serves."""
    if metadata is None:
        return []
    violations: list[Violation] = []
    seen: set[str] = set()
    for definition in registry:
        cls = definition.resource_cls
        if definition.name in seen or cls.__module__.startswith("resource_engine."):
            continue  # a tenant-scoped copy, or one of the engine's own resources
        seen.add(definition.name)
        tenant = definition.tenant_field
        fixed = [tenant] if tenant else []
        fields = dict.fromkeys([*fixed, *definition.filterable, *definition.sortable])
        missing = [
            f for f in fields if indexed(registry, metadata, definition.name, [f], fixed) is False
        ]
        path, line = _where(cls) if missing else ("?", 0)
        for field_name in missing:
            index = ", ".join(dict.fromkeys([*fixed, field_name]))
            violations.append(
                Violation(
                    code="RE-C012",
                    path=path,
                    line=line,
                    message=f"{definition.name}: lists filter or sort by {field_name} "
                    "with no index, so they scan the table",
                    hint=f"Add an index on {definition.name}({index}) in a migration. If a scan "
                    "costs less (a small table, a rarely used filter), drop the field from "
                    "Listing or ignore it in [tool.resource-engine.check.ignore].",
                    target=f"{definition.name}.{field_name}",
                )
            )
    return violations
