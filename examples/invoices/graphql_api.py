"""The example's GraphQL schema, for its documents and the contract check
(``[tool.resource-engine] graphql``; ``resource-engine docs graphql``).

The schema depends only on the registry, so it is built here over an in-memory
store, without the application's database or broker. To serve it, use
``mount_graphql(app, registry, manager)`` with the application's manager
(docs/graphql.md).
"""

from __future__ import annotations

from graphql import GraphQLSchema
from resource_engine import ResourceManager
from resource_engine.testing import InMemoryBlobStore, InMemoryStore
from resource_engine_graphql import GraphQLAdapter

from invoices.bootstrap import tenant_registry


def schema() -> GraphQLSchema:
    """The GraphQL schema of the invoices API."""
    store = InMemoryStore.from_registry(tenant_registry)
    manager = ResourceManager(tenant_registry, store.unit_of_work, blob_store=InMemoryBlobStore())
    return GraphQLAdapter(tenant_registry, manager).schema
