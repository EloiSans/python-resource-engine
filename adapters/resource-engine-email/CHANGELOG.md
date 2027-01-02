# Changelog: resource-engine-email

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

First release.

- Email over SMTP (`SmtpEmailSender`, extra `smtp`)
- Email through Postmark and SendGrid, and their bounce and complaint webhooks (`PostmarkEmailSender`, `parse_postmark`, extra `postmark`; `SendGridEmailSender`, `parse_sendgrid`, extra `sendgrid`)
