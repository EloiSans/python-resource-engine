"""Business actions (use cases) attached to a resource."""

from __future__ import annotations

import re
from typing import Any, ClassVar, Generic, Literal

from pydantic import BaseModel

from resource_engine.application.context import DataT, EntityT, OperationContext


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


class Action(Generic[EntityT, DataT]):  # noqa: UP046 - PEP 695 has no defaults before 3.13
    """A business operation that is neither CRUD nor a plain state transition.

    Subclass it, document it with a docstring and implement ``execute``. The engine
    validates the input, opens the unit of work, loads the entity (for instance
    actions), runs ``before_action`` / ``after_action`` hooks, commits and publishes
    events. ``execute`` may be sync or async.

    ``Action[Invoice, ApplyDiscount]`` names the record's class and the input's
    model, so type checkers and editors know ``ctx.entity`` and ``ctx.data``
    when ``execute`` takes an ``OperationContext[Invoice, ApplyDiscount]``.
    Use ``None`` for the record of a collection action, or for no input. The
    parameters are optional and only for typing: ``input_schema`` is what
    validates the input.

    Attributes:
        name: Public name (defaults to the snake_case class name).
        input_schema: Pydantic model for the input, or ``None``.
        output_schema: Pydantic model for the result. If ``None`` the resource's
            ``read`` schema is used for instance actions returning the entity.
        instance: ``True`` if the action targets one entity (``/{id}/actions/x``),
            ``False`` for collection-level actions (``/actions/x``).
        load_permission: For instance actions, what the caller needs to see the
            record before acting on it. ``"get"`` (the default): ``<resource>:get``
            as well as ``<resource>:action:<name>``. ``None``: the action's
            permission is enough. The action then never answers with the
            record's ``read`` schema (without an ``output_schema`` it returns
            what ``execute`` returns), and a refused caller who can't read the
            record gets a 404, as if it didn't exist.
    """

    name: ClassVar[str | None] = None
    input_schema: ClassVar[type[BaseModel] | None] = None
    output_schema: ClassVar[type[BaseModel] | None] = None
    instance: ClassVar[bool] = True
    load_permission: ClassVar[Literal["get"] | None] = "get"

    @classmethod
    def action_name(cls) -> str:
        """The action's name: ``name``, or the class name in snake case."""
        return cls.name or _snake(cls.__name__)

    def execute(self, ctx: OperationContext[EntityT, DataT]) -> Any:  # pragma: no cover - abstract
        """Run the action. ``ctx.entity`` is the record (``None`` for collection actions); the
        return value is the response."""
        raise NotImplementedError
