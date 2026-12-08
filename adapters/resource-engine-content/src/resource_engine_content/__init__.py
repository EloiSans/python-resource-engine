"""Content services for Resource Engine documents: scanning, text extraction and
rendering. Install the extras you use:
``resource-engine-content[clamav,tika,gotenberg]``."""

__all__ = [
    "ClamAvScanner",
    "GotenbergPdfConverter",
    "TikaTextExtractor",
]

#: Imported on first use, so each needs only its own extra.
_LAZY = {
    "ClamAvScanner": "resource_engine_content.clamav",
    "GotenbergPdfConverter": "resource_engine_content.gotenberg",
    "TikaTextExtractor": "resource_engine_content.tika",
}


def __getattr__(name: str):  # type: ignore[no-untyped-def]
    if name in _LAZY:
        import importlib

        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(name)
