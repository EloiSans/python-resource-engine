"""HTTP routes for documents attached to resources.

Owner routes (``/{resource}/{id}/documents...``) are added for resources with
document slots; download and confirmation live under the documents resource.
Annotations are evaluated eagerly here (no ``from __future__ import annotations``):
FastAPI needs the per-resource id and slot types defined inside the builder.

With an authorizer, the manager checks ``<resource>:attach|detach|download:<slot>``
and the owner's visibility.
"""

import re
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Path, Query, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field
from resource_engine import DocumentSlot, ResourceDefinition, ResourceManager
from resource_engine.documents import DocumentRead, content_disposition
from resource_engine.errors import DocumentSlotNotFound, DocumentTooLarge, OperationNotEnabled
from resource_engine.ports.storage import SupportsPresignedUrls

CHUNK = 1024 * 1024
MULTIPART_OVERHEAD = 16 * 1024


class UploadRequest(BaseModel):
    """Body of an upload request: the file's name, type and size."""

    filename: str = Field(min_length=1, max_length=1000, description="Original file name")
    content_type: str = Field(min_length=3, max_length=255, description="MIME type")
    size: int | None = Field(default=None, ge=0, description="Size in bytes, if known")


class PresignedUpload(BaseModel):
    """A presigned request the client sends the file with, straight to the store."""

    url: str
    method: str
    headers: dict[str, str]
    expires_at: datetime


class UploadTicketOut(BaseModel):
    """Answer to an upload request: the pending document and where to upload its content."""

    document: DocumentRead
    upload: PresignedUpload


def content_type_pattern(slot: DocumentSlot) -> str:
    """The MIME types ``slot`` accepts, as a pattern (``image/*`` is any image
    type), parameters allowed (``text/plain; charset=utf-8``)."""
    alternatives = [
        re.escape(t).replace(r"\*", "[^;]*").replace(r"\?", "[^;]") for t in slot.content_types
    ]
    return f"^({'|'.join(alternatives)})(;.*)?$"


def filename_pattern(slot: DocumentSlot) -> str | None:
    """File names ``slot`` accepts (its ``extensions``, any case), as a pattern:
    a plain name kept whole when stored. ``None`` when any name is taken."""
    if not slot.extensions:
        return None
    endings = [
        "".join(f"[{c}{c.upper()}]" if c.isalpha() else re.escape(c) for c in extension)
        for extension in slot.extensions
    ]
    return f"^[A-Za-z0-9_-][A-Za-z0-9._-]{{0,150}}({'|'.join(endings)})$"


def _attach_route(
    router: APIRouter,
    docs: Any,
    name: str,
    id_type: Any,
    slot: DocumentSlot,
    actor_dependency: Any,
) -> None:
    file_encoding: dict[str, Any] = {"contentType": ", ".join(slot.content_types)}
    if pattern := filename_pattern(slot):
        example = f"file{slot.extensions[0]}"
        file_encoding["headers"] = {
            "Content-Disposition": {
                "description": f"The file name matches {pattern}",
                "schema": {
                    "type": "string",
                    "example": f'form-data; name="file"; filename="{example}"',
                },
            }
        }

    @router.post(
        f"/{{entity_id}}/documents/{slot.name}",
        response_model=DocumentRead,
        status_code=status.HTTP_201_CREATED,
        summary=f"Upload a document to {slot.name} of a {name} entity",
        description=slot.description or "",
        operation_id=f"{name}_attach_{slot.name}",
        openapi_extra={
            "requestBody": {
                "content": {"multipart/form-data": {"encoding": {"file": file_encoding}}}
            }
        },
    )
    async def attach_document(
        request: Request,
        entity_id: id_type = Path(...),
        file: UploadFile = File(...),
        actor: Any = Depends(actor_dependency),
    ) -> Any:
        declared = request.headers.get("content-length")
        limit = slot.max_bytes
        if declared and declared.isdigit() and int(declared) > limit + MULTIPART_OVERHEAD:
            raise DocumentTooLarge(
                f"The request has {declared} bytes; slot {slot.name!r} allows {limit}",
                details={"max_bytes": limit},
            )
        return await docs.attach(
            name,
            entity_id,
            slot.name,
            _chunks(file),
            filename=file.filename or "file",
            content_type=file.content_type or "application/octet-stream",
            actor=actor,
        )


def _upload_route(
    router: APIRouter,
    docs: Any,
    name: str,
    id_type: Any,
    slot: DocumentSlot,
    actor_dependency: Any,
) -> None:
    # the shared UploadRequest, with what this slot takes beside its $ref
    properties: dict[str, Any] = {
        "content_type": {"pattern": content_type_pattern(slot)},
        "size": {"maximum": slot.max_bytes},
    }
    if pattern := filename_pattern(slot):
        properties["filename"] = {"pattern": pattern}

    @router.post(
        f"/{{entity_id}}/documents/{slot.name}/uploads",
        response_model=UploadTicketOut,
        status_code=status.HTTP_201_CREATED,
        summary=f"Request a direct (presigned) upload to {slot.name}",
        description="PUT the file to `upload.url` with `upload.headers`, then POST "
        "`/documents/{id}/confirm`.",
        operation_id=f"{name}_request_upload_{slot.name}",
        openapi_extra={
            "requestBody": {"content": {"application/json": {"schema": {"properties": properties}}}}
        },
    )
    async def request_upload(
        payload: UploadRequest,
        entity_id: id_type = Path(...),
        actor: Any = Depends(actor_dependency),
    ) -> Any:
        ticket = await docs.request_upload(
            name,
            entity_id,
            slot.name,
            filename=payload.filename,
            content_type=payload.content_type,
            size=payload.size,
            actor=actor,
        )
        return UploadTicketOut(
            document=ticket.document,
            upload=PresignedUpload(
                url=ticket.upload.url,
                method=ticket.upload.method,
                headers=ticket.upload.headers,
                expires_at=ticket.upload.expires_at,
            ),
        )


def _refuse(definition: ResourceDefinition, slot: str, mode: Literal["api", "presigned"]) -> None:
    """A slot without a route for ``mode``: unknown, or taking other uploads."""
    if slot not in definition.document_slots:
        raise DocumentSlotNotFound(
            f"Resource {definition.name!r} has no document slot {slot!r}",
            hint=f"Slots: {', '.join(definition.document_slots)}",
        )
    other = "presigned uploads" if mode == "api" else "uploads through the API"
    raise OperationNotEnabled(f"Slot {slot!r} only accepts {other}")


async def _chunks(file: UploadFile) -> AsyncIterator[bytes]:
    while chunk := await file.read(CHUNK):
        yield chunk


def add_owner_document_routes(
    router: APIRouter,
    definition: ResourceDefinition,
    manager: ResourceManager,
    actor_dependency: Any,
) -> None:
    """``/{id}/documents`` routes on the owner resource's router."""
    if manager.documents is None or not definition.document_slots:
        return
    docs = manager.documents
    name = definition.name
    slots = definition.document_slots
    SlotName = Literal[tuple(slots)]  # type: ignore[valid-type]  # OpenAPI enum
    IdType = definition.id_type

    @router.get(
        "/{entity_id}/documents",
        response_model=list[DocumentRead],
        summary=f"Documents of a {name} entity",
        operation_id=f"{name}_documents",
    )
    async def list_documents(
        entity_id: IdType = Path(...),  # type: ignore[valid-type]
        slot: SlotName | None = Query(None),  # type: ignore[valid-type]
        actor: Any = Depends(actor_dependency),
    ) -> Any:
        return await docs.list(name, entity_id, slot, actor=actor)

    # one operation per slot, at the same URLs: each documents what its slot
    # takes (types, file name endings, size), which a {slot} parameter can't
    for slot_def in slots.values():
        if slot_def.allows("api"):
            _attach_route(router, docs, name, IdType, slot_def, actor_dependency)
        if isinstance(docs.store, SupportsPresignedUrls) and slot_def.allows("presigned"):
            _upload_route(router, docs, name, IdType, slot_def, actor_dependency)

    # any other slot, or one that doesn't take this kind of upload: the
    # engine's own answer (404 RE-E601, 405 RE-E003), not a bare 405
    @router.post("/{entity_id}/documents/{slot}", include_in_schema=False)
    async def attach_elsewhere(slot: str) -> None:
        _refuse(definition, slot, "api")

    if isinstance(docs.store, SupportsPresignedUrls):

        @router.post("/{entity_id}/documents/{slot}/uploads", include_in_schema=False)
        async def upload_elsewhere(slot: str) -> None:
            _refuse(definition, slot, "presigned")

    @router.delete(
        "/{entity_id}/documents/{document_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        summary="Detach a document",
        operation_id=f"{name}_detach_document",
    )
    async def detach_document(
        entity_id: IdType = Path(...),  # type: ignore[valid-type]
        document_id: str = Path(...),
        actor: Any = Depends(actor_dependency),
    ) -> Response:
        await docs.detach(name, entity_id, document_id, actor=actor)
        return Response(status_code=204)


def build_document_content_router(
    manager: ResourceManager,
    *,
    actor_dependency: Any,
    redirect_downloads: bool = False,
) -> APIRouter:
    """``/documents/{id}/content`` and ``/documents/{id}/confirm``."""
    docs = manager.documents
    assert docs is not None
    router = APIRouter(prefix=f"/{docs.resource}", tags=[docs.resource])

    @router.get(
        "/{document_id}/content",
        summary="Download a document",
        response_class=StreamingResponse,
        responses={
            200: {
                "content": {"application/octet-stream": {}},
                "description": "The document's content, with its own content type",
            },
            307: {"description": "Redirect to a presigned URL"},
        },
    )
    async def download(
        document_id: str = Path(...), actor: Any = Depends(actor_dependency)
    ) -> Response:
        if redirect_downloads and isinstance(docs.store, SupportsPresignedUrls):
            url = await docs.download_url(document_id, actor=actor)
            return RedirectResponse(url.url, status_code=307)
        document, stream = await docs.open(document_id, actor=actor)
        headers = {
            "Content-Disposition": content_disposition(document.filename),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        }
        if document.size is not None:
            headers["Content-Length"] = str(document.size)
        return StreamingResponse(stream, media_type=document.content_type, headers=headers)

    @router.post(
        "/{document_id}/confirm",
        response_model=DocumentRead,
        summary="Confirm a presigned upload",
    )
    async def confirm(document_id: str = Path(...), actor: Any = Depends(actor_dependency)) -> Any:
        return await docs.confirm_upload(document_id, actor=actor)

    return router
