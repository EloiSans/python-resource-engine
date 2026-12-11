"""Choosing among action patterns (``invoices:*``, ``*:list``) the ones that
apply to an action, most specific first. Rate-limit costs, concurrency limits
and resource limits use the permission syntax for actions."""

from __future__ import annotations

from collections.abc import Iterable


def specificity(pattern: str) -> tuple[int, int]:
    """How specific a pattern is: more named segments, then fewer wildcards
    (``invoices:create`` > ``invoices:*`` > ``*:action:*`` > ``*``)."""
    parts = pattern.split(":")
    wildcards = parts.count("*")
    return (len(parts) - wildcards, -wildcards)


def most_specific_first(patterns: Iterable[str], action: str) -> list[str]:
    """The patterns matching ``action``, the most specific first (an exact
    name before ``invoices:*`` before ``*``); ties keep their order."""
    from resource_engine.authz.catalog import action_matches

    matching = [p for p in patterns if action_matches(p, action)]
    return sorted(matching, key=specificity, reverse=True)


__all__ = ["most_specific_first", "specificity"]
