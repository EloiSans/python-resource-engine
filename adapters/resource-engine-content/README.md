# resource-engine-content

Content services for Resource Engine documents: scanning, text extraction and
rendering. Install the extras you use:
`resource-engine-content[clamav,tika,gotenberg]`.

- `ClamAvScanner` (`[clamav]`, no dependencies): a document processor that
  streams each upload to `clamd` (`INSTREAM`, TCP or a Unix socket) and
  rejects infected files.
- `TikaTextExtractor` (`[tika]`): the text of PDF, Office, OpenDocument,
  e-mail, HTML and images (OCR) through an Apache Tika server.
- `GotenbergPdfConverter` (`[gotenberg]`): generated HTML documents to PDF
  through Gotenberg (headless Chromium behind an HTTP API).

See [documents](https://github.com/EloiSans/python-resource-engine/blob/main/docs/documents.md).
Part of [Resource Engine](https://github.com/EloiSans/python-resource-engine#readme).
