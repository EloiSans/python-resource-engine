"""Email senders for Resource Engine. Install the extras you use:
``resource-engine-email[smtp,postmark,sendgrid]``."""

__all__ = [
    "PostmarkEmailSender",
    "SendGridEmailSender",
    "SmtpEmailSender",
    "parse_postmark",
    "parse_sendgrid",
]

#: Imported on first use, so each needs only its own extra.
_LAZY = {
    "PostmarkEmailSender": "resource_engine_email.postmark",
    "SendGridEmailSender": "resource_engine_email.sendgrid",
    "SmtpEmailSender": "resource_engine_email.smtp",
    "parse_postmark": "resource_engine_email.postmark",
    "parse_sendgrid": "resource_engine_email.sendgrid",
}


def __getattr__(name: str):  # type: ignore[no-untyped-def]
    if name in _LAZY:
        import importlib

        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(name)
