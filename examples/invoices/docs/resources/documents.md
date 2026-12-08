# documents

Files attached to entities of other resources.

Business resources declare slots (``documents = [DocumentSlot(...)]``); the
engine stores each file's content in the blob store and its metadata here.
Documents are created, replaced and removed through the owner resource
(``attach`` / ``detach``), never directly.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Operacions](#operacions) · [Camps](#camps) · [Màquina d'estats](#màquina-d-estats)

## Àmbit de negoci

Documents

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Lists documents, filterable by owner, slot and status. | — |
| `get` | crud | Returns a document's metadata. | — |
| `confirm` | transition | The content is stored and needs no processing. | només valida, canvia l'estat i confirma |
| `start_processing` | transition | The content is stored and goes to the pipeline. | només valida, canvia l'estat i confirma |
| `reject` | transition | The pipeline or the upload check refused it. | només valida, canvia l'estat i confirma |
| `discard` | transition | The document is detached or its upload expired. | només valida, canvia l'estat i confirma |
| `complete` | transition | The pipeline accepted the document. | només valida, canvia l'estat i confirma |

## Camps

| Camp | Tipus | En crear | Notes | Descripció |
|---|---|---|---|---|
| `id` | `str` | — | — | Document identifier |
| `owner_resource` | `str` | — | — | Resource the document belongs to |
| `owner_id` | `str` | — | — | Identifier of the owning entity |
| `slot` | `str` | — | — | Slot of the owning resource |
| `status` | `str` | — | el canvien les transicions | pending, processing, available, rejected or deleted |
| `filename` | `str` | — | — | Original file name (sanitised) |
| `content_type` | `str` | — | — | MIME type |
| `size` | `int \| None` | — | — | Size in bytes |
| `sha256` | `str \| None` | — | — | SHA-256 of the content, hex |
| `created_at` | `datetime \| None` | — | — | When it was attached |
| `created_by` | `str \| None` | — | — | Actor that attached it |
| `metadata` | `dict[str, Any]` | — | — | Data from processing |
| `error` | `str \| None` | — | — | Why processing rejected it |

Auditoria: s'auditen els canvis i els intents denegats.

## Màquina d'estats

Life of a document from upload to deletion.

```mermaid
stateDiagram-v2
    pending: Pending
    processing: Processing
    available: Available
    rejected: Rejected
    deleted: Deleted
    [*] --> pending
    pending --> available: confirm
    pending --> processing: start_processing
    pending --> rejected: reject
    pending --> deleted: discard
    processing --> available: complete
    processing --> rejected: reject
    processing --> deleted: discard
    available --> deleted: discard
    rejected --> deleted: discard
    deleted --> [*]
```

| Estat | Nom | Descripció |
|---|---|---|
| `pending` (inicial) | Pending | Upload requested; the content is not confirmed yet. |
| `processing` | Processing | Stored and waiting for the processing pipeline. |
| `available` | Available | Stored, verified and processed; it can be downloaded. |
| `rejected` | Rejected | The pipeline refused it (see ``error``). |
| `deleted` (final) | Deleted | Detached; the content is purged from the store. |

| Transició | Origen | Destí | Descripció | Permís | Passos |
|---|---|---|---|---|---|
| `confirm` | `pending` | `available` | The content is stored and needs no processing. | `documents:transition:confirm` | — |
| `start_processing` | `pending` | `processing` | The content is stored and goes to the pipeline. | `documents:transition:start_processing` | — |
| `reject` | `pending` | `rejected` | The pipeline or the upload check refused it. | `documents:transition:reject` | — |
| `discard` | `pending` | `deleted` | The document is detached or its upload expired. | `documents:transition:discard` | — |
| `complete` | `processing` | `available` | The pipeline accepted the document. | `documents:transition:complete` | — |
| `reject` | `processing` | `rejected` | The pipeline or the upload check refused it. | `documents:transition:reject` | — |
| `discard` | `processing` | `deleted` | The document is detached or its upload expired. | `documents:transition:discard` | — |
| `discard` | `available` | `deleted` | The document is detached or its upload expired. | `documents:transition:discard` | — |
| `discard` | `rejected` | `deleted` | The document is detached or its upload expired. | `documents:transition:discard` | — |
