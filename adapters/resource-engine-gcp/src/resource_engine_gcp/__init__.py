"""Google Cloud adapters for Resource Engine: Pub/Sub, Cloud Storage, Firestore and
BigQuery. Install the extras you use: ``resource-engine-gcp[pubsub,storage,firestore,bigquery]``."""

from resource_engine_gcp.pubsub import PubSubMessagePublisher
from resource_engine_gcp.pubsub_source import PubSubMessageSource, decode_pubsub_push

__all__ = [
    "BigQueryEngine",
    "FirestoreStore",
    "GcsBlobStore",
    "PubSubMessagePublisher",
    "PubSubMessageSource",
    "decode_pubsub_push",
    "gcs_token",
]

#: Imported on first use, so each needs only its own extra.
_LAZY = {
    "BigQueryEngine": "resource_engine_gcp.bigquery",
    "FirestoreStore": "resource_engine_gcp.firestore",
    "GcsBlobStore": "resource_engine_gcp.storage",
    "gcs_token": "resource_engine_gcp.storage",
}


def __getattr__(name: str):  # type: ignore[no-untyped-def]
    if name in _LAZY:
        import importlib

        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(name)
