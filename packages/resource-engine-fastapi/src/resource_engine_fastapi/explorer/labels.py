"""The explorer's texts, in English with Catalan and Spanish catalogues
(``explorer/locale/<locale>/LC_MESSAGES/explorer.mo``, compiled from the
``.po`` files next to them). Shared by the standalone explorer and the
documentation site's console."""

from __future__ import annotations

import gettext
from functools import cache
from importlib.resources import files

from resource_engine.templates import locale_candidates

DOMAIN = "explorer"

#: Every text, by key: the English message is the catalogue's id.
LABELS: dict[str, str] = {
    # operations (the try-it console)
    "intro": "Calls the running API with your token. Reads only, unless you allow changes.",
    "token": "Access token or API key",
    "token_hint": "Kept in this browser tab only",
    "allow_changes": "Allow changes (create, update, delete, transitions, actions)",
    "changes_off": "This operation changes data: tick “Allow changes” first.",
    "header": "header",
    "body": "Body (JSON)",
    "send": "Send",
    "send_change": "Send the change",
    "try_change": "Try without saving",
    "dry_run_note": "Dry run: the change ran and was rolled back. Nothing was saved.",
    "sending": "Sending…",
    "missing": "Fill in",
    "bad_json": "The body is not valid JSON",
    "unreachable": "The API could not be reached",
    "why": "Why was it refused?",
    "next": "Allowed transitions now",
    "none": "none",
    "upload_note": "Files are uploaded with the multipart form; use another client.",
    "who_am_i": "What can I do?",
    "who_intro": "Your roles and the actions you may perform, from the running API.",
    "explain_editors": (
        "Only policy editors can see the full explanation. What the API says about you:"
    ),
    "your_roles": "Your roles",
    "not_granted": "not granted",
    "download": "Download",
    "export_check": "Check the export",
    # the standalone page
    "explorer": "Explorer",
    # events
    "events_intro": (
        "Events committed from now on that you may see: those about records you can read. "
        "Payloads and events about no record need the events:read permission."
    ),
    "connect": "Connect",
    "disconnect": "Disconnect",
    "pause": "Pause",
    "resume": "Resume",
    "clear": "Clear",
    "filter_resource": "Resource (channel)",
    "filter_type": "Event type",
    "filter_version": "Schema version",
    "filter_id": "Record id",
    "any": "any",
    "connected": "Connected: waiting for events…",
    "disconnected": "Disconnected",
    "envelope": "Envelope",
    "record": "Record as you can read it",
    "payload": "Payload",
    "payload_hidden": "The payload needs the events:read permission.",
    "deliveries": "Handled by",
    "no_deliveries": "No consumer has reported handling it yet.",
    "deliveries_off": "Consumer results are not recorded (no activity log).",
    # jobs
    "jobs_intro": (
        "The jobs the running workers registered. Run now asks a worker to run one at once: "
        "single jobs still wait for their lease, so they run on one worker at a time."
    ),
    "schedule": "Schedule",
    "workers": "Workers",
    "worker": "Worker",
    "last_run": "Last run",
    "every": "every {every}",
    "at": "at {times}",
    "cron": "cron {expression}",
    "next_run": "next {when}",
    "single": "one worker at a time (lease {ttl})",
    "never": "not run yet",
    "runs": "Runs",
    "run_now": "Run now",
    "no_jobs": "No worker has registered jobs yet.",
    "when": "When",
    "outcome": "Outcome",
    "duration": "Duration",
    "error": "Error",
    "request_pending": "Waiting for a worker…",
    "request_done": "Finished: {status}",
    "show": "Show",
    "due": "Due",
    "overdue": "overdue",
    "no_timers": "No timed transition is waiting on this record.",
    # the list
    "worker_jobs": "worker",
    "filter": "Filter by verb, path or description",
    "fires": "Fires",
    "after_in": "after {after} in {states} (counted from {since})",
    "verb_get": "read",
    "verb_post": "create or run",
    "verb_put": "replace",
    "verb_patch": "change",
    "verb_delete": "delete",
    "verb_pub": "publish an event",
    "verb_msg": "a message from another system",
    "verb_sub": "watch events live",
    "verb_cron": "runs on a schedule",
    # the accordions of a resource
    "group_crud": "CRUD",
    "group_lifecycle": "Transitions and actions",
    "group_relations": "Relations",
    "group_documents": "Documents",
    "group_export": "Export and print",
    "group_events": "Events (pub/sub)",
    "group_schedule": "Schedule (cron)",
    "group_other": "Other",
    # publishing (PUB)
    "dry_run": "Dry run",
    "publish": "Publish",
    "confirm_type": "Type the event's name to publish it",
    "confirm_needed": "Type {type} in the confirmation field to publish it.",
    "publish_off": "Publishing by hand is turned off in this application; dry runs work.",
    "publish_note": (
        "A dry run checks the payload against the event and the consumers that read it. "
        "Publishing writes it to the outbox, tagged origin=console and audited; the "
        "worker sends it like any other event."
    ),
    "no_problems": "The payload fits the event and its consumers.",
    "problems_blocking": "The payload doesn't fit the event: it can't be published.",
    "problems_consumers": "The event accepts it, but some consumers would refuse it.",
    "published": "Published to the outbox:",
    "deprecated": "deprecated",
    "check": "Check",
    "field": "Field",
    "message": "Message",
    "check_event": "the event",
    "check_consumer": "consumer",
    # messages from other systems (MSG)
    "consumed_section": "consumed",
    "consumed_intro": (
        "Messages the application receives from other systems, by consumer. A dry run "
        "checks one with the consumer's own rules; running the consumer calls its handlers."
    ),
    "check_message": "Check without running",
    "run_consumer": "Run the consumer",
    "confirm_message": "Type the message's type to run the consumer",
    "confirm_message_needed": "Type {type} in the confirmation field to run the consumer.",
    "run_off": "Running consumers by hand is turned off in this application; dry runs work.",
    "run_not_allowed": "Running the consumer needs the consumers:run permission.",
    "consume_note": (
        "A dry run validates the data like the consumer does, without calling any handler. "
        "Running hands it to the application's message processor as a first delivery and "
        "shows what it decided; nothing is sent to the broker. Each run is audited."
    ),
    "consumer_accepts": "The consumer accepts it. The data its handlers would get:",
    "consumer_rejects": "The consumer would reject it, without retries",
    "handled_by": "Handled by",
    "payload_schema": "JSON schema of the data",
    "outcome_ack": "Handled: the message would be acknowledged",
    "outcome_duplicate": "Already processed: the message would be acknowledged",
    "outcome_retry": "Failed: the message would be retried",
    "outcome_dead_letter": "Failed: the message would go to the dead letters",
    # signing in
    "authorize": "Authorize",
    "authorize_note": "Sign in with the identity provider, or paste a token or API key below.",
    "signed_in_as": "Signed in as {name}",
    "sign_out": "Sign out",
    "sign_in_failed": "The sign-in failed",
    # outbox and dead letters
    "messages_section": "messages",
    "messages_intro": (
        "Where events wait to be sent, and the ones consumers gave up on. Sending one again "
        "reaches only the consumers that didn't handle it."
    ),
    "outbox_summary": "Messages not sent yet: the relay keeps retrying them",
    "dlq_summary": "Messages consumers gave up on",
    "verb_outbox": "waiting to be sent",
    "verb_dlq": "given up",
    "outbox_empty": "Every message has been sent.",
    "no_dead_letters": "No consumer has given up on a message.",
    "event": "Event",
    "attempts": "Attempts",
    "consumer": "Consumer",
    "send_again": "Send again",
    "sent_again": "Back in the queue: the relay sends it again.",
    "not_in_outbox": "not in the outbox any more",
    "refresh": "Refresh",
    # curl
    "copy_curl": "Copy as curl",
    "copied": "Copied to the clipboard. $TOKEN stands for your token.",
}


@cache
def _translation(locale: str) -> gettext.NullTranslations:
    directory = files(__package__) / "locale"
    return gettext.translation(DOMAIN, str(directory), languages=[locale], fallback=True)


def labels(locale: str | None = None) -> dict[str, str]:
    """Every text in ``locale`` (``ca-ES`` falls back to ``ca``, then English)."""
    out = {}
    candidates = [c for c in locale_candidates(locale) if c] if locale else []
    for key, message in LABELS.items():
        text = message
        for candidate in candidates:
            found = _translation(candidate).gettext(message)
            if found != message:
                text = found
                break
        out[key] = text
    return out


def locales() -> list[str]:
    """Languages the explorer is translated into (plus English)."""
    root = files(__package__) / "locale"
    found = [p.name for p in root.iterdir() if (p / "LC_MESSAGES" / f"{DOMAIN}.mo").is_file()]
    return sorted({"en", *found})


__all__ = ["DOMAIN", "LABELS", "labels", "locales"]
