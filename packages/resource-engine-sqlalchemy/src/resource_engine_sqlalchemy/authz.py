"""Tables and imperative mapping for the permission resources."""

from __future__ import annotations

from dataclasses import dataclass

from resource_engine.authz import Policy, Role, RoleAssignment
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    text,
)
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import registry as orm_registry


@dataclass(frozen=True)
class AuthzTables:
    """The tables of policies, roles and role assignments."""

    policies: Table
    roles: Table
    assignments: Table


def authz_tables(metadata: MetaData, prefix: str = "resource_engine_authz") -> AuthzTables:
    """Declare the permission tables on your metadata (create them with migrations)."""
    return AuthzTables(
        policies=Table(
            f"{prefix}_policies",
            metadata,
            Column("id", String(32), primary_key=True),
            Column("name", String(200), nullable=False),
            Column("description", Text),
            Column("effect", String(5), nullable=False),
            Column("subjects", JSON, nullable=False),
            Column("actions", JSON, nullable=False),
            Column("condition", JSON),
            Column("enabled", Boolean, nullable=False, default=True),
            Column("created_at", DateTime(timezone=True)),
            Column("created_by", String(200)),
            Column("updated_at", DateTime(timezone=True)),
            Column("updated_by", String(200)),
        ),
        roles=Table(
            f"{prefix}_roles",
            metadata,
            Column("name", String(100), primary_key=True),
            Column("description", Text),
            Column("created_at", DateTime(timezone=True)),
        ),
        assignments=Table(
            f"{prefix}_role_assignments",
            metadata,
            Column("id", String(32), primary_key=True),
            Column("role", String(100), nullable=False, index=True),
            Column("principal", String(300), index=True),
            Column("group", String(300), index=True),
            Column("created_at", DateTime(timezone=True)),
            Column("created_by", String(200)),
        ),
    )


def map_authz(mapper_registry: orm_registry, tables: AuthzTables) -> None:
    """Map the permission entities (once per process; later calls are ignored)."""
    for entity, table in (
        (Policy, tables.policies),
        (Role, tables.roles),
        (RoleAssignment, tables.assignments),
    ):
        if sa_inspect(entity, raiseerr=False) is None:
            mapper_registry.map_imperatively(entity, table)


def api_keys_table(metadata: MetaData, name: str = "resource_engine_api_keys") -> Table:
    """API keys (``registry.register_api_keys``): only the secret's hash is stored."""
    return Table(
        name,
        metadata,
        Column("id", String(32), primary_key=True),
        Column("name", String(200), nullable=False),
        Column("secret_hash", String(64), nullable=False),
        Column("roles", JSON, nullable=False),
        Column("tenant", String(200), index=True),
        Column("status", String(16), nullable=False),
        Column("expires_at", DateTime(timezone=True)),
        Column("last_used_at", DateTime(timezone=True)),
        Column("created_at", DateTime(timezone=True)),
        Column("created_by", String(300), index=True),
        Column("scopes", JSON, nullable=False, server_default=text("'[]'")),
        Column("allowed_networks", JSON, nullable=False, server_default=text("'[]'")),
        Column("rate_limit", Integer),
        Column("previous_secret_hash", String(64)),
        Column("previous_valid_until", DateTime(timezone=True)),
        Column("status_changed_at", DateTime(timezone=True)),
    )


def map_api_keys(mapper_registry: orm_registry, table: Table) -> None:
    """Map ``ApiKey`` to ``table`` (once per process)."""
    from resource_engine.authz import ApiKey

    if sa_inspect(ApiKey, raiseerr=False) is None:
        mapper_registry.map_imperatively(ApiKey, table)
