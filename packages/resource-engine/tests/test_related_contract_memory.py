"""The ``related`` conformance case on the in-memory store."""

import pytest
from resource_engine.testing import InMemoryStore
from resource_engine.testing.contracts import RelatedContract, related_contract_registry


class TestInMemoryRelated(RelatedContract):
    @pytest.fixture
    def contract_uow_factory(self):
        return InMemoryStore.from_registry(related_contract_registry()).unit_of_work
