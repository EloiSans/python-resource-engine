"""Typed lifecycle hooks and their dispatcher."""

from __future__ import annotations

import inspect
import types
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from resource_engine.errors import ConfigurationError, ExternalEffectInTransaction

if TYPE_CHECKING:
    from resource_engine.application.context import OperationContext

type Hook = Callable[[OperationContext], Awaitable[None] | None]

_EXTERNAL_EFFECT_ATTR = "__resource_engine_external_effect__"
_POINTS_ATTR = "__resource_engine_hook_points__"


class HookPoint(StrEnum):
    """Points of the lifecycle where hooks can run. See docs/lifecycle.md for the order."""

    BEFORE_VALIDATE = "before_validate"
    AFTER_VALIDATE = "after_validate"
    BEFORE_CREATE = "before_create"
    AFTER_CREATE = "after_create"
    BEFORE_UPDATE = "before_update"
    AFTER_UPDATE = "after_update"
    BEFORE_DELETE = "before_delete"
    AFTER_DELETE = "after_delete"
    BEFORE_TRANSITION = "before_transition"
    AFTER_TRANSITION = "after_transition"
    BEFORE_ACTION = "before_action"
    AFTER_ACTION = "after_action"
    BEFORE_ATTACH = "before_attach"
    AFTER_ATTACH = "after_attach"
    BEFORE_DETACH = "before_detach"
    AFTER_DETACH = "after_detach"
    AFTER_COMMIT = "after_commit"

    @property
    def transactional(self) -> bool:
        """Whether hooks at this point run inside the unit of work."""
        return self not in (
            HookPoint.BEFORE_VALIDATE,
            HookPoint.AFTER_VALIDATE,
            HookPoint.AFTER_COMMIT,
        )


# Points that accept a ``:qualifier`` (transition event or action name).
QUALIFIABLE = {
    HookPoint.BEFORE_TRANSITION,
    HookPoint.AFTER_TRANSITION,
    HookPoint.BEFORE_ACTION,
    HookPoint.AFTER_ACTION,
    HookPoint.BEFORE_ATTACH,
    HookPoint.AFTER_ATTACH,
    HookPoint.BEFORE_DETACH,
    HookPoint.AFTER_DETACH,
}


def external_effect[F: Callable[..., Any]](fn: F) -> F:
    """Mark a hook as producing external effects (emails, HTTP calls, messages).

    Such hooks may only be registered at ``after_commit``; the engine refuses any
    other point at bootstrap with RE-E104.
    """
    setattr(fn, _EXTERNAL_EFFECT_ATTR, True)
    return fn


def has_external_effect(fn: Callable[..., Any]) -> bool:
    """Whether ``fn`` was marked as having an effect outside the transaction
    (``external_effect``)."""
    return bool(getattr(fn, _EXTERNAL_EFFECT_ATTR, False))


@dataclass(frozen=True)
class HookKey:
    """Where a hook runs: a hook point and, for transitions and actions, which one."""

    point: HookPoint
    qualifier: str | None = None

    def __str__(self) -> str:
        return f"{self.point.value}:{self.qualifier}" if self.qualifier else self.point.value

    @classmethod
    def parse(cls, raw: str | HookPoint) -> HookKey:
        """The key for ``"point"`` or ``"point:qualifier"``."""
        if isinstance(raw, HookPoint):
            return cls(raw)
        name, _, qualifier = raw.partition(":")
        try:
            point = HookPoint(name)
        except ValueError:
            valid = ", ".join(p.value for p in HookPoint)
            raise ConfigurationError(
                f"Unknown hook point {raw!r}",
                hint=f"Use one of: {valid}",
                doc="docs/lifecycle.md#hook-points",
            ) from None
        if qualifier and point not in QUALIFIABLE:
            raise ConfigurationError(
                f"Hook point {name!r} does not accept a qualifier ({raw!r})",
                hint="Only the transition, action, attach and detach points accept ':<name>'.",
                doc="docs/lifecycle.md#hook-points",
            )
        return cls(point, qualifier or None)


def _callable_name(fn: Callable[..., Any]) -> str:
    return getattr(fn, "__qualname__", None) or repr(fn)


class HookMarks:
    """Where a hook runs, said next to its code: ``@hook.before("create")``.

    The decorators only mark the function (it stays a plain function, callable
    in tests); the resource lists the marked functions, or the modules holding
    them, in ``hooks = [...]``. Targets are the hook points without their
    ``before_`` / ``after_`` prefix, with the usual qualifier:
    ``"create"``, ``"update"``, ``"transition:approve"``, ``"action:recalculate"``,
    ``"attach:signed_pdf"``. Stack them to run a function at several points.
    """

    def before[F: Callable[..., Any]](self, *targets: str) -> Callable[[F], F]:
        """Run the hook before each target (inside the transaction, except validate)."""
        return self._mark("before", targets)

    def after[F: Callable[..., Any]](self, *targets: str) -> Callable[[F], F]:
        """Run the hook after each target (inside the transaction, except validate)."""
        return self._mark("after", targets)

    def after_commit[F: Callable[..., Any]](self, fn: F) -> F:
        """Run the hook once the transaction has committed (external effects go here)."""
        return _add_points(fn, (HookKey(HookPoint.AFTER_COMMIT),))

    def _mark[F: Callable[..., Any]](
        self, prefix: str, targets: tuple[str, ...]
    ) -> Callable[[F], F]:
        if not targets:
            raise ConfigurationError(
                f"@hook.{prefix}() needs at least one target",
                hint=f'For example @hook.{prefix}("create", "update").',
                doc="docs/lifecycle.md#hook-points",
            )
        keys = tuple(HookKey.parse(f"{prefix}_{target}") for target in targets)
        return lambda fn: _add_points(fn, keys)


def _add_points[F: Callable[..., Any]](fn: F, keys: tuple[HookKey, ...]) -> F:
    if not callable(fn):
        raise ConfigurationError(f"@hook marks functions, not {fn!r}")
    setattr(fn, _POINTS_ATTR, (*keys, *hook_points(fn)))
    return fn


def hook_points(fn: Any) -> tuple[HookKey, ...]:
    """The points ``@hook`` decorators marked ``fn`` for, in the order written."""
    return tuple(getattr(fn, _POINTS_ATTR, ()))


#: The decorators: ``@hook.before(...)``, ``@hook.after(...)``, ``@hook.after_commit``.
hook = HookMarks()


def _marked(raw: Sequence[Any], owner: str) -> dict[HookKey, list[Hook]]:
    """``hooks = [fn, module, ...]``: marked functions, and those defined in modules."""
    found: dict[HookKey, list[Hook]] = {}
    for item in raw:
        if isinstance(item, types.ModuleType):
            fns = [
                value
                for value in vars(item).values()
                if inspect.isfunction(value)
                and value.__module__ == item.__name__
                and hook_points(value)
            ]
            if not fns:
                raise ConfigurationError(
                    f"{owner}: the module {item.__name__} has no functions marked with @hook",
                    hint='Mark each hook with @hook.before("create") or similar.',
                    doc="docs/lifecycle.md#declaring-hooks",
                )
        elif callable(item):
            if not hook_points(item):
                raise ConfigurationError(
                    f"{owner}: the hook {_callable_name(item)!r} says nowhere where it runs",
                    hint='Mark it with @hook.before("create"), @hook.after(...) or '
                    "@hook.after_commit, or use hooks = {point: [fn]}.",
                    doc="docs/lifecycle.md#declaring-hooks",
                )
            fns = [item]
        else:
            raise ConfigurationError(
                f"{owner}: hooks lists functions or modules, not {item!r}",
                doc="docs/lifecycle.md#declaring-hooks",
            )
        for fn in fns:
            for key in hook_points(fn):
                listed = found.setdefault(key, [])
                if fn not in listed:  # listed on its own and through its module: once
                    listed.append(fn)
    return found


def normalize_hooks(
    raw: Mapping[str | HookPoint, Hook | Sequence[Hook]] | Sequence[Any], *, owner: str
) -> dict[HookKey, tuple[Hook, ...]]:
    """Validate a ``hooks`` declaration and return it keyed by HookKey.

    Either a list of functions marked with ``@hook`` (or modules holding them),
    or the mapping ``{"before_create": [fn], ...}``.
    """
    if not isinstance(raw, Mapping):
        raw = _marked(raw, owner)  # type: ignore[assignment]
    result: dict[HookKey, tuple[Hook, ...]] = {}
    for raw_key, value in raw.items():  # type: ignore[union-attr]
        key = raw_key if isinstance(raw_key, HookKey) else HookKey.parse(raw_key)
        fns: Iterable[Hook] = (value,) if callable(value) else value
        fns = tuple(fns)
        for fn in fns:
            if not callable(fn):
                raise ConfigurationError(
                    f"Hook {fn!r} registered at {key} of {owner} is not callable"
                )
            if has_external_effect(fn) and key.point is not HookPoint.AFTER_COMMIT:
                raise ExternalEffectInTransaction(
                    f"The hook {_callable_name(fn)!r} registered at {str(key)!r} of {owner} "
                    "produces external effects.",
                    hint="Move it to 'after_commit' or record a domain event instead.",
                    doc="docs/lifecycle.md#external-effects",
                )
        result[key] = result.get(key, ()) + fns
    return result


class HookDispatcher:
    """Runs hooks for a lifecycle point: generic ones first, then qualified ones."""

    def __init__(self, hooks: Mapping[HookKey, Sequence[Hook]]) -> None:
        self._hooks = hooks

    def for_point(self, point: HookPoint, qualifier: str | None = None) -> list[Hook]:
        """The hooks for ``point``: generic ones, then those for ``qualifier``."""
        hooks = list(self._hooks.get(HookKey(point), ()))
        if qualifier:
            hooks.extend(self._hooks.get(HookKey(point, qualifier), ()))
        return hooks

    async def run(
        self, point: HookPoint, ctx: OperationContext, qualifier: str | None = None
    ) -> None:
        """Run the hooks for ``point`` in order, awaiting async ones."""
        for fn in self.for_point(point, qualifier):
            try:
                result = fn(ctx)
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:
                exc.add_note(
                    f"[resource-engine] raised by hook {_callable_name(fn)!r} at "
                    f"{point.value}{':' + qualifier if qualifier else ''} "
                    f"of resource {ctx.resource.name!r}"
                )
                raise
