"""Reference document processors for the processing pipeline.

```python
from resource_engine.documents import ContentTypeCheck, DocumentPipeline, TextExtraction
from resource_engine_content import ClamAvScanner, TikaTextExtractor

DocumentPipeline(manager.documents, [
    ClamAvScanner("clamav", 3310),                      # first: nothing else reads malware
    ContentTypeCheck(),                                 # the bytes match the declared type
    TextExtraction(TikaTextExtractor(http, "http://tika:9998"), slot="texts"),
]).register(router)
```

- ``ContentTypeCheck`` reads the first bytes and rejects documents whose
  content is not what their declared type or their name says (an executable
  uploaded as ``image/png``, a PDF named ``invoice.pdf.exe``). It knows the
  common signatures (PDF, PNG, JPEG, GIF, WebP, TIFF, ZIP and Office files,
  Windows and Linux executables).
- ``TextExtraction`` stores the document's text as a derived ``text/plain``
  document (in ``slot``) and its length, page count and language as metadata,
  for search or classification. Text comes from a ``TextExtractor``:
  ``BuiltinTextExtractor`` reads plain text, CSV, JSON, XML and Word
  (``.docx``) files without dependencies; Apache Tika (``resource-engine-content[tika]``)
  reads PDF, Office, images (OCR) and hundreds more.
- Antivirus: ``ClamAvScanner`` (``resource-engine-content[clamav]``).
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, override
from xml.etree import ElementTree

from resource_engine.documents.model import DocumentRead, NewDocument
from resource_engine.documents.pipeline import DocumentProcessor, OpenContent, ProcessingResult

# ------------------------------------------------------------ content types

#: (signature, offset, detected type). ZIP covers Office Open XML and ODF.
SIGNATURES: tuple[tuple[bytes, int, str], ...] = (
    (b"%PDF-", 0, "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", 0, "image/png"),
    (b"\xff\xd8\xff", 0, "image/jpeg"),
    (b"GIF87a", 0, "image/gif"),
    (b"GIF89a", 0, "image/gif"),
    (b"WEBP", 8, "image/webp"),
    (b"II*\x00", 0, "image/tiff"),
    (b"MM\x00*", 0, "image/tiff"),
    (b"PK\x03\x04", 0, "application/zip"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", 0, "application/x-ole-storage"),
    (b"MZ", 0, "application/x-msdownload"),
    (b"\x7fELF", 0, "application/x-executable"),
)

#: Declared types each detected type may stand for.
COMPATIBLE: dict[str, tuple[str, ...]] = {
    "application/zip": (
        "application/zip",
        "application/vnd.openxmlformats-officedocument.",
        "application/vnd.oasis.opendocument.",
        "application/epub+zip",
        "application/java-archive",
    ),
    "application/x-ole-storage": (
        "application/msword",
        "application/vnd.ms-excel",
        "application/vnd.ms-powerpoint",
        "application/vnd.ms-outlook",
    ),
}

EXECUTABLES = frozenset({"application/x-msdownload", "application/x-executable"})

#: The file name endings of each detected type. A name with one of these
#: endings must hold that type: ``.pdf`` on a PNG is rejected.
EXTENSIONS: dict[str, tuple[str, ...]] = {
    "application/pdf": (".pdf",),
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg", ".jpe", ".jfif"),
    "image/gif": (".gif",),
    "image/webp": (".webp",),
    "image/tiff": (".tif", ".tiff"),
    "application/zip": (
        ".zip", ".docx", ".docm", ".dotx", ".xlsx", ".xlsm", ".xltx", ".pptx", ".pptm",
        ".potx", ".odt", ".ods", ".odp", ".odg", ".epub", ".jar",
    ),
    "application/x-ole-storage": (".doc", ".dot", ".xls", ".xlt", ".ppt", ".pot", ".msg"),
}  # fmt: skip

#: Endings that run code when opened on a desktop, refused whatever the content.
EXECUTABLE_EXTENSIONS = frozenset({
    ".exe", ".dll", ".com", ".scr", ".pif", ".cpl", ".msi", ".msp", ".bat", ".cmd",
    ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".lnk",
    ".reg", ".sh", ".app", ".apk", ".elf", ".so", ".dylib",
})  # fmt: skip


def _extension(filename: str) -> str:
    """The last ending of a name, lowercased (``""`` without one)."""
    stem, dot, ending = filename.lower().rpartition(".")
    return f".{ending}" if dot and stem else ""


def detect(head: bytes) -> str | None:
    """The type the first bytes show (``None``: no known signature, e.g. text)."""
    for signature, offset, kind in SIGNATURES:
        if head[offset : offset + len(signature)] == signature:
            return kind
    return None


async def read_head(content: OpenContent, size: int = 64) -> bytes:
    """The first ``size`` bytes of a document, to sniff its type."""
    head = b""
    stream = content()
    try:
        async for chunk in stream:
            head += chunk
            if len(head) >= size:
                break
    finally:
        closing = getattr(stream, "aclose", None)
        if closing is not None:
            await closing()
    return head[:size]


class ContentTypeCheck(DocumentProcessor):
    """Rejects documents whose bytes don't match their declared type.

    Also rejects names that say otherwise: one ending in a type's extension
    must hold that type (``report.pdf`` that is a PNG), and names ending in
    ``refused_extensions`` (``.exe``, ``.js``...) are rejected whatever they hold.

    Args:
        allow_unknown: Accept content with no known signature (text, CSV,
            JSON...) whatever its declared type, unless that type is one with
            a signature (a "PDF" that doesn't start with ``%PDF-``).
        refused_extensions: Name endings always rejected (default
            ``EXECUTABLE_EXTENSIONS``).
    """

    name = "content_type"

    def __init__(
        self,
        *,
        allow_unknown: bool = True,
        refused_extensions: frozenset[str] = EXECUTABLE_EXTENSIONS,
    ) -> None:
        self.allow_unknown = allow_unknown
        self.refused_extensions = frozenset(e.lower() for e in refused_extensions)

    @override
    def accepts(self, document: DocumentRead) -> bool:
        return True

    @override
    async def process(self, document: DocumentRead, content: OpenContent) -> ProcessingResult:
        declared = document.content_type.split(";")[0].strip().lower()
        detected = detect(await read_head(content))
        if detected in EXECUTABLES:
            return ProcessingResult(reject=f"the content is an executable ({detected})")
        ending = _extension(document.filename)
        if ending in self.refused_extensions:
            return ProcessingResult(reject=f"files named *{ending} are not accepted")
        named = next((kind for kind, endings in EXTENSIONS.items() if ending in endings), None)
        if named is not None and named != detected:
            return ProcessingResult(
                reject=f"the name ends in {ending}, but the content is {detected or 'not ' + named}"
            )
        if detected is None:
            claimed = {kind for _, _, kind in SIGNATURES}
            if declared in claimed or not self.allow_unknown:
                return ProcessingResult(reject=f"the content is not {declared}")
            return ProcessingResult(metadata={"declared": declared, "detected": None})
        allowed = COMPATIBLE.get(detected, (detected,))
        if not any(declared == a or (a.endswith(".") and declared.startswith(a)) for a in allowed):
            return ProcessingResult(reject=f"declared {declared}, but the content is {detected}")
        return ProcessingResult(metadata={"declared": declared, "detected": detected})


# --------------------------------------------------------------------- text


@dataclass(frozen=True)
class ExtractedText:
    """Text a processor extracted from a document."""

    text: str
    pages: int | None = None
    language: str | None = None


class TextExtractor(Protocol):
    """Turns a document's content into text (``None``: not a type it reads)."""

    def handles(self, content_type: str) -> bool:
        """Whether this extractor reads ``content_type``."""
        ...

    async def extract(self, content: OpenContent, content_type: str) -> ExtractedText | None:
        """The text of ``content``, or ``None`` when it has none."""
        ...


async def read_all(content: OpenContent, max_bytes: int) -> bytes:
    """A document's content, refused past ``max_bytes``."""
    data = bytearray()
    async for chunk in content():
        data += chunk
        if len(data) > max_bytes:
            raise ValueError(f"more than {max_bytes} bytes")
    return bytes(data)


_TEXT_TYPES = ("text/", "application/json", "application/xml", "application/csv")
_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class _Unsafe(ValueError):
    """A .docx built to attack the reader: oversized when unpacked, or with a DTD."""


def _docx_text(data: bytes, max_bytes: int) -> str:
    """The paragraphs of an uploaded (untrusted) .docx. The XML is read only
    when it unpacks to at most ``max_bytes`` (a small zip can unpack to
    gigabytes) and has no DTD: Word never writes one, and entity definitions
    are how XML parsers are attacked."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.getinfo("word/document.xml").file_size > max_bytes:
            raise _Unsafe("word/document.xml unpacks past the limit")
        with archive.open("word/document.xml") as part:
            xml = part.read(max_bytes + 1)
    if len(xml) > max_bytes:
        raise _Unsafe("word/document.xml unpacks past the limit")
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise _Unsafe("word/document.xml declares a DTD")
    root = ElementTree.fromstring(xml)  # noqa: S314 - size-capped, no DTD: nothing to expand
    paragraphs = []
    for paragraph in root.iter(f"{_WORD}p"):
        paragraphs.append("".join(t.text or "" for t in paragraph.iter(f"{_WORD}t")))
    return "\n".join(paragraphs)


class BuiltinTextExtractor(TextExtractor):
    """Plain text, CSV, JSON, XML and Word (``.docx``), with no dependencies.

    Args:
        max_bytes: Larger documents are skipped (no text). For ``.docx``, also
            the most its text part may unpack to; one with a DTD is skipped.
    """

    def __init__(self, *, max_bytes: int = 20 * 1024 * 1024) -> None:
        self.max_bytes = max_bytes

    @override
    def handles(self, content_type: str) -> bool:
        kind = content_type.split(";")[0].strip().lower()
        return kind.startswith(_TEXT_TYPES) or kind == _DOCX

    @override
    async def extract(self, content: OpenContent, content_type: str) -> ExtractedText | None:
        try:
            data = await read_all(content, self.max_bytes)
        except ValueError:
            return None
        kind = content_type.split(";")[0].strip().lower()
        if kind == _DOCX:
            try:
                return ExtractedText(_docx_text(data, self.max_bytes))
            except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, _Unsafe):
                return None
        charset = re.search(r"charset=([\w-]+)", content_type)
        for encoding in (charset.group(1) if charset else "utf-8", "utf-8-sig", "latin-1"):
            try:
                return ExtractedText(data.decode(encoding))
            except (UnicodeDecodeError, LookupError):
                continue
        return None  # pragma: no cover - latin-1 decodes anything


class TextExtraction(DocumentProcessor):
    """Extracts each document's text: a derived ``text/plain`` document in
    ``slot`` (when given) and ``characters``, ``pages``, ``language`` as metadata.

    Args:
        extractors: Tried in order; the first that handles the type is used.
        slot: Slot of the owner for the text document (``None``: metadata only).
        preview: Characters of the text kept in the metadata (``0``: none).
        accepts: Which documents to read (default: every type an extractor handles).
    """

    name = "text"

    def __init__(
        self,
        *extractors: TextExtractor,
        slot: str | None = None,
        preview: int = 0,
        accepts: Callable[[DocumentRead], bool] | None = None,
    ) -> None:
        self.extractors: Sequence[TextExtractor] = extractors or (BuiltinTextExtractor(),)
        self.slot = slot
        self.preview = preview
        self._accepts = accepts

    def _extractor(self, content_type: str) -> TextExtractor | None:
        return next((e for e in self.extractors if e.handles(content_type)), None)

    @override
    def accepts(self, document: DocumentRead) -> bool:
        if self.slot is not None and document.slot == self.slot:
            return False  # never extract the extracted text again
        if self._accepts is not None:
            return self._accepts(document)
        return self._extractor(document.content_type) is not None

    @override
    async def process(self, document: DocumentRead, content: OpenContent) -> ProcessingResult:
        extractor = self._extractor(document.content_type)
        if extractor is None:
            return ProcessingResult()
        found = await extractor.extract(content, document.content_type)
        if found is None:
            return ProcessingResult(metadata={"extracted": False})
        metadata: dict[str, Any] = {"extracted": True, "characters": len(found.text)}
        if found.pages is not None:
            metadata["pages"] = found.pages
        if found.language:
            metadata["language"] = found.language
        if self.preview:
            metadata["preview"] = found.text[: self.preview]
        derived = []
        if self.slot is not None and found.text.strip():
            stem = document.filename.rsplit(".", 1)[0] or "document"
            derived.append(
                NewDocument(
                    slot=self.slot,
                    content=found.text.encode("utf-8"),
                    filename=f"{stem}.txt",
                    content_type="text/plain; charset=utf-8",
                )
            )
        return ProcessingResult(metadata=metadata, derived=derived)


async def chunks(data: bytes, size: int = 64 * 1024) -> AsyncIterator[bytes]:
    """``data`` as an async stream (tests, extractors that buffer)."""
    for start in range(0, len(data), size):
        yield data[start : start + size]


__all__ = [
    "EXECUTABLE_EXTENSIONS",
    "BuiltinTextExtractor",
    "ContentTypeCheck",
    "ExtractedText",
    "TextExtraction",
    "TextExtractor",
    "chunks",
    "detect",
    "read_all",
    "read_head",
]
