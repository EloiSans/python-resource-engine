# Changelog: resource-engine-azure

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- Service Bus publisher and consumer source, Blob Storage documents, Event Grid publisher
- Email through Microsoft Graph `sendMail` (`GraphEmailSender`, extra `graph`)
- Cosmos DB repository: search (`icontains`) compiled to `CONTAINS(..., true)`; `ne`, `nin`, `not` and `None` in an `in` list keep the records without a value, as the in-memory store does
