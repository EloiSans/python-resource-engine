# resource-engine-email

Email senders for Resource Engine. Install the extras you use:
`resource-engine-email[smtp,postmark,sendgrid]`.

- `SmtpEmailSender` (`[smtp]`, on `aiosmtplib`): any SMTP server or provider
  relay (SES, Postmark, SendGrid, Microsoft 365, Postfix). STARTTLS or
  implicit TLS (port 465); no TLS only for a local catcher.
- `PostmarkEmailSender` and `parse_postmark` (`[postmark]`): Postmark's HTTP
  API and its bounce and complaint webhooks.
- `SendGridEmailSender` and `parse_sendgrid` (`[sendgrid]`): SendGrid's HTTP
  API and its event webhook.

Permanent refusals are `EmailRejected` (RE-E502, dead-lettered); connection
problems, 429s, 5xx and SMTP 4xx answers are `RemoteCallFailed` (RE-E501,
retried). Amazon SES is in `resource-engine-aws[ses]`, Microsoft Graph in
`resource-engine-azure[graph]`.

SMTP is tested against Mailpit (`axllent/mailpit`, see `compose.emulators.yaml`,
SMTP on port 1026). See [email](https://github.com/EloiSans/python-resource-engine/blob/main/docs/email.md).
Part of [Resource Engine](https://github.com/EloiSans/python-resource-engine#readme).
