"""Consumer contracts (Pact) of the REST repositories an application uses.

An application whose resources live in another service (``RestRepository``)
expects that service to answer in a certain way. ``PactContract`` writes those
expectations down as a Pact file, derived from the declarations: for each
remote resource and each operation it enables, the request the repository
sends (path and method from its ``RestEndpoint``, body from its schemas) and
the answer it needs (status, and a body of the read schema's shape). Values
are matched by type, so the contract states shapes, never business values.

Each interaction is checked by running the real ``RestRepository`` against
Pact's mock server (``check(name)``: ``ok`` or the mismatch). ``write``
writes the file to hand to the provider, who verifies it against the service
(for a Resource Engine service: ``resource_engine_fastapi.testing.verify_pacts``).

Provider states are named ``"<resource> <id> exists"``. Pact's anonymous usage
statistics are off unless ``PACT_DO_NOT_TRACK`` is already set. Requires
``pact-python`` (extra ``pact``). See docs/qa.md.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx
from resource_engine import ListQuery, ResourceRegistry
from resource_engine.testing import Lifecycle, sample

from resource_engine_http.rest import (
    RestEndpoint,
    RestRepository,
    default_list_params,
    default_parse_page,
)

os.environ.setdefault("PACT_DO_NOT_TRACK", "true")  # no usage statistics sent

#: The id of the record the interactions read, change and delete.
RECORD_ID = 1
#: An id no record has, for the "missing" interaction.
MISSING_ID = 999_999

Exercise = Callable[[RestRepository[Any]], Awaitable[None]]


__all__ = ["MISSING_ID", "RECORD_ID", "PactContract", "state"]


def state(resource: str, entity_id: Any = RECORD_ID) -> str:
    """The provider state of an interaction that needs a record."""
    return f"{resource} {entity_id} exists"


class PactContract:
    """What the application expects of the services behind its REST repositories.

    Args:
        registry: The application's resources.
        endpoints: Resource name → the ``RestEndpoint`` its repository uses.
        consumer, provider: The names in the Pact file.
        samples: As for ``Lifecycle``: valid create data the schemas can't tell
            (``{"<resource>:create": {...}}``).
    """

    def __init__(
        self,
        registry: ResourceRegistry,
        endpoints: Mapping[str, RestEndpoint[Any]],
        *,
        consumer: str,
        provider: str,
        samples: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        import pact  # noqa: F401  (fail here, not in a check, when it's missing)

        self.registry = registry
        self.endpoints = dict(endpoints)
        self.consumer = consumer
        self.provider = provider
        self.lifecycle = Lifecycle(registry, samples=samples)

    # ---------------------------------------------------------------- listing

    def interactions(self) -> list[str]:
        """Every interaction: ``<resource>:<operation>`` (``get:missing`` too)."""
        out = []
        for name in sorted(self.endpoints):
            d = self.registry.get(name)
            endpoint = self.endpoints[name]
            if d.enabled("get"):
                out += [f"{name}:get", f"{name}:get:missing"]
            if d.enabled("list") and _default_list(endpoint):
                out.append(f"{name}:list")
            if d.enabled("create") and "create" in d.schemas:
                out.append(f"{name}:create")
            if d.enabled("update") and "update" in d.schemas:
                out.append(f"{name}:update")
            if d.enabled("delete"):
                out.append(f"{name}:delete")
        return out

    # ---------------------------------------------------------------- running

    def check(self, name: str) -> str:
        """Check one interaction against the mock: ``ok``, or what went wrong.
        Runs its own event loop: call it from synchronous code (or a thread)."""
        try:
            self._run([name], None)
        except Exception as exc:
            text = " ".join(str(exc).split())
            return f"{type(exc).__name__}: {text}"[:600]
        return "ok"

    def write(self, directory: str | Path, names: Sequence[str] | None = None) -> Path:
        """Check ``names`` (default: every interaction) together and write the
        Pact file to ``directory``; its path."""
        directory = Path(directory)
        self._run(list(names if names is not None else self.interactions()), directory)
        return directory / f"{self.consumer}-{self.provider}.json"

    def _run(self, names: Sequence[str], directory: Path | None) -> None:
        from pact import Pact

        contract = Pact(self.consumer, self.provider).with_specification("V4")
        steps = [(name, self._interaction(contract, name)) for name in names]
        with contract.serve() as server:
            asyncio.run(self._exercise(str(server.url), steps))
        if directory is not None:
            directory.mkdir(parents=True, exist_ok=True)
            contract.write_file(directory, overwrite=True)

    async def _exercise(self, url: str, steps: Sequence[tuple[str, Exercise]]) -> None:
        async with httpx.AsyncClient(base_url=url) as client:
            for name, exercise in steps:
                resource = name.split(":", 1)[0]
                await exercise(RestRepository(client, self.endpoints[resource]))

    # ---------------------------------------------------------- interactions

    def _read(self, resource: str) -> dict[str, Any]:
        """A record as the service returns it: the read schema's sample, with
        the create sample's values and the record's id."""
        d = self.registry.get(resource)
        schema = d.schemas["read"].model_json_schema()
        body = dict(sample(schema, schema.get("$defs", {}), resource))
        if "create" in d.schemas:
            body.update({k: v for k, v in self.lifecycle.payload(resource).items() if k in body})
        body[self.endpoints[resource].id_field] = RECORD_ID
        return body

    def _interaction(self, contract: Any, name: str) -> Exercise:
        from pact import match

        resource, operation, *rest = name.split(":")
        endpoint = self.endpoints[resource]
        read = self._read(resource)
        item = endpoint.item_path.format(path=endpoint.path, id=RECORD_ID)
        json = "application/json"
        if operation == "get" and rest == ["missing"]:
            missing = endpoint.item_path.format(path=endpoint.path, id=MISSING_ID)
            (
                contract.upon_receiving(f"a request for a {resource} record that doesn't exist")
                .with_request("GET", missing)
                .will_respond_with(404)
            )

            async def get_missing(repo: RestRepository[Any]) -> None:
                assert await repo.get(MISSING_ID) is None

            return get_missing
        if operation == "get":
            (
                contract.upon_receiving(f"a request for {resource} {RECORD_ID}")
                .given(state(resource))
                .with_request("GET", item)
                .will_respond_with(200)
                .with_body(match.like(read), content_type=json)
            )

            async def get(repo: RestRepository[Any]) -> None:
                assert await repo.get(RECORD_ID) is not None

            return get
        if operation == "list":
            query = ListQuery()
            params = {k: str(v) for k, v in default_list_params(query).items()}
            (
                contract.upon_receiving(f"a request for a page of {resource}")
                .given(state(resource))
                .with_request("GET", endpoint.path)
                .with_query_parameters(params)
                .will_respond_with(200)
                .with_body(
                    {"items": match.each_like(read), "total": match.int(1)}, content_type=json
                )
            )

            async def list_(repo: RestRepository[Any]) -> None:
                assert (await repo.list(query)).items

            return list_
        if operation == "create":
            entity = endpoint.to_entity(self.lifecycle.payload(resource))
            if getattr(entity, endpoint.id_field, None) is not None:
                setattr(entity, endpoint.id_field, None)
            (
                contract.upon_receiving(f"a new {resource} record")
                .with_request("POST", endpoint.path)
                .with_body(match.like(endpoint.to_payload(entity)), content_type=json)
                .will_respond_with(201)
                .with_body(match.like(read), content_type=json)
            )

            async def create(repo: RestRepository[Any]) -> None:
                await repo.add(endpoint.to_entity(self.lifecycle.payload(resource)))

            return create
        if operation == "update":
            (
                contract.upon_receiving(f"a change to {resource} {RECORD_ID}")
                .given(state(resource))
                .with_request(endpoint.update_method, item)
                .with_body(
                    match.like(endpoint.to_payload(endpoint.to_entity(read))), content_type=json
                )
                .will_respond_with(200)
                .with_body(match.like(read), content_type=json)
            )

            async def update(repo: RestRepository[Any]) -> None:
                await repo.update(endpoint.to_entity(read))

            return update
        if operation == "delete":
            (
                contract.upon_receiving(f"the deletion of {resource} {RECORD_ID}")
                .given(state(resource))
                .with_request("DELETE", item)
                .will_respond_with(204)
            )

            async def delete(repo: RestRepository[Any]) -> None:
                await repo.delete(endpoint.to_entity(read))

            return delete
        raise ValueError(f"unknown interaction {name!r}")


def _default_list(endpoint: RestEndpoint[Any]) -> bool:
    """Whether the endpoint lists the way ``resource-engine-fastapi`` does: the
    only list whose answer the contract can describe."""
    return endpoint.list_params is default_list_params and endpoint.parse_page is default_parse_page
