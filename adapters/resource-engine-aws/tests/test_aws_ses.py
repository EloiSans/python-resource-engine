"""SesEmailSender against the AWS Emulator: verified senders deliver, others
are refused for good (RE-E502)."""

from __future__ import annotations

import uuid

import pytest
from aiobotocore.config import AioConfig
from aiobotocore.session import get_session
from resource_engine.email import Mailer, attachment
from resource_engine.errors import EmailRejected, RemoteCallFailed
from resource_engine.ports.email import EmailMessage
from resource_engine.templates import StringTemplates
from resource_engine_aws import SesEmailSender

from .conftest import CA, ENDPOINT


@pytest.fixture
async def ses():
    async with get_session().create_client(
        "sesv2",
        endpoint_url=ENDPOINT,
        region_name="us-east-1",
        aws_access_key_id="emulator",
        aws_secret_access_key="emulator",
        verify=CA,
        config=AioConfig(inject_host_prefix=False),
    ) as client:
        yield client


@pytest.mark.emulator("aws")
async def test_an_unverified_sender_is_refused_for_good(ses):
    """The emulator keeps new identities pending (no way to verify them), so
    it shows SES's refusal; delivery is checked with a recording client below."""
    domain = f"{uuid.uuid4().hex[:8]}.example.com"
    await ses.create_email_identity(EmailIdentity=domain)  # pending verification
    templates = StringTemplates({"email/hi.subject.txt": "Hola $name", "email/hi.txt": "Hola"})
    mailer = Mailer(SesEmailSender(ses), templates, from_address=f"Factures <factures@{domain}>")
    with pytest.raises(EmailRejected) as info:
        await mailer.send("hi", ["ada@example.com"], {"name": "Ada"})
    assert "MessageRejected" in info.value.details["reason"]


async def test_the_request_carries_the_mime_document():
    seen = {}

    class Client:
        async def send_email(self, **request):
            seen.update(request)
            return {"MessageId": "ses-1"}

    templates = StringTemplates({"email/hi.subject.txt": "Hola $name", "email/hi.txt": "Hola"})
    sender = SesEmailSender(Client(), configuration_set="transactional")
    mailer = Mailer(sender, templates, from_address="Factures <factures@example.com>")
    provider_id = await mailer.send(
        "hi",
        ["ada@example.com"],
        {"name": "Ada"},
        bcc=["hidden@example.com"],
        attachments=[attachment("a.pdf", b"%PDF")],
        message_id="<1@example.com>",
    )
    assert provider_id == "ses-1"
    assert seen["FromEmailAddress"] == "factures@example.com"
    assert seen["Destination"]["BccAddresses"] == ["hidden@example.com"]
    assert seen["ConfigurationSetName"] == "transactional"
    raw = seen["Content"]["Raw"]["Data"]
    assert b"Message-ID: <1@example.com>" in raw and b"Bcc" not in raw
    assert b"From: Factures <factures@example.com>" in raw and b'filename="a.pdf"' in raw


async def test_throttling_is_retried():
    from botocore.exceptions import ClientError

    class Throttled:
        async def send_email(self, **request):
            assert request["EmailTags"] == [{"Name": "template", "Value": "hi"}]
            raise ClientError(
                {"Error": {"Code": "TooManyRequestsException", "Message": "slow"}}, "SendEmail"
            )

    message = EmailMessage(
        sender="a@x.com", to=["b@x.com"], subject="x", text="x", tags={"template": "hi"}
    )
    with pytest.raises(RemoteCallFailed):
        await SesEmailSender(Throttled()).send(message)


def test_ses_notifications():
    import json

    from resource_engine_aws import parse_ses

    bounce = {
        "notificationType": "Bounce",
        "mail": {"messageId": "m1"},
        "bounce": {
            "bounceType": "Permanent",
            "bouncedRecipients": [{"emailAddress": "a@x.com", "diagnosticCode": "550"}],
        },
    }
    [event] = parse_ses({"Type": "Notification", "Message": json.dumps(bounce)})
    assert (event.kind, event.address, event.permanent, event.message_id) == (
        "bounce", "a@x.com", True, "m1",
    )  # fmt: skip
    complaint = {"eventType": "Complaint", "complaint": {"complainedRecipients": [
        {"emailAddress": "b@x.com"}]}}  # fmt: skip
    assert parse_ses(complaint)[0].kind == "complaint"
    assert parse_ses({"Type": "SubscriptionConfirmation", "SubscribeURL": "https://x"}) == []


@pytest.mark.emulator("aws")
async def test_eventbridge_accepts_the_events():
    from datetime import UTC, datetime

    from resource_engine.messaging import EventEnvelope
    from resource_engine_aws import EventBridgePublisher

    async with get_session().create_client(
        "events",
        endpoint_url=ENDPOINT,
        region_name="us-east-1",
        aws_access_key_id="emulator",
        aws_secret_access_key="emulator",
        verify=CA,
        config=AioConfig(inject_host_prefix=False),
    ) as events:
        bus = f"bus-{uuid.uuid4().hex[:8]}"
        await events.create_event_bus(Name=bus)
        publisher = EventBridgePublisher(events, bus=bus, source="com.example.invoices")
        sent = [
            EventEnvelope(type="InvoiceApproved", payload={"n": n}, occurred_at=datetime.now(UTC))
            for n in range(12)  # two batches
        ]
        await publisher.publish(sent)


async def test_eventbridge_entries_and_failures():
    import json
    from datetime import UTC, datetime

    from resource_engine.errors import PublishFailed
    from resource_engine.messaging import EventEnvelope
    from resource_engine_aws import EventBridgePublisher

    calls = []

    class Events:
        async def put_events(self, Entries):
            calls.append(Entries)
            return {
                "Entries": [{"EventId": "1"}, {"ErrorCode": "ThrottlingException"}][: len(Entries)]
            }

    sent = [
        EventEnvelope(type="InvoiceApproved", payload={"n": n}, occurred_at=datetime.now(UTC),
                      resource="invoices")
        for n in range(2)
    ]  # fmt: skip
    publisher = EventBridgePublisher(Events(), bus="invoices", source="com.example.invoices")
    with pytest.raises(PublishFailed) as info:
        await publisher.publish(sent)
    assert info.value.failed_ids == [sent[1].id]
    entry = calls[0][0]
    assert entry["DetailType"] == "InvoiceApproved" and entry["EventBusName"] == "invoices"
    assert json.loads(entry["Detail"])["id"] == sent[0].id
    assert entry["Resources"] == ["com.example.invoices:invoices"]


async def test_athena_runs_polls_and_types_the_results():
    from decimal import Decimal

    from resource_engine.errors import RemoteCallFailed
    from resource_engine_aws import AthenaEngine

    class Athena:
        def __init__(self, final="SUCCEEDED"):
            self.states = ["RUNNING", final]
            self.request = None

        async def start_query_execution(self, **request):
            self.request = request
            return {"QueryExecutionId": "q1"}

        async def get_query_execution(self, QueryExecutionId):
            state = self.states.pop(0)
            return {
                "QueryExecution": {
                    "Status": {"State": state, "StateChangeReason": "scanned too much"}
                }
            }

        async def get_query_results(self, **kw):
            meta = {
                "ColumnInfo": [
                    {"Name": "id", "Type": "integer"},
                    {"Name": "amount", "Type": "decimal"},
                ]
            }
            if "NextToken" not in kw:
                return {
                    "ResultSet": {
                        "ResultSetMetadata": meta,
                        "Rows": [
                            {"Data": [{"VarCharValue": "id"}, {"VarCharValue": "amount"}]},
                            {"Data": [{"VarCharValue": "1"}, {"VarCharValue": "10.50"}]},
                        ],
                    },
                    "NextToken": "t",
                }
            return {
                "ResultSet": {
                    "ResultSetMetadata": meta,
                    "Rows": [{"Data": [{"VarCharValue": "2"}, {}]}],
                }
            }

        async def stop_query_execution(self, QueryExecutionId):
            pass

    # fmt: skip

    client = Athena()
    engine = AthenaEngine(client, database="sales", poll=0)
    rows = await engine.query("SELECT id, amount FROM t WHERE region = ?", ["it's"])
    assert rows == [{"id": 1, "amount": Decimal("10.50")}, {"id": 2, "amount": None}]
    assert client.request["ExecutionParameters"] == ["'it''s'"]
    assert client.request["QueryExecutionContext"] == {"Database": "sales"}
    with pytest.raises(RemoteCallFailed, match="scanned too much"):
        await AthenaEngine(Athena(final="FAILED"), poll=0).query("SELECT 1", [])


async def test_athena_keeps_hostile_values_out_of_the_query():
    """Values travel as ExecutionParameters, each one SQL string literal; the
    QueryString holds none of them."""
    from dataclasses import dataclass

    from resource_engine import ListQuery
    from resource_engine.querying import QueryEngineRepository
    from resource_engine_aws import AthenaEngine
    from resource_engine_aws.athena import athena_literal

    hostile = ["x' OR '1'='1", "'; DROP TABLE sales; --", "a''b", "\\'; SELECT 1; --"]

    class Athena:
        def __init__(self):
            self.requests = []

        async def start_query_execution(self, **request):
            self.requests.append(request)
            return {"QueryExecutionId": "q1"}

        async def get_query_execution(self, QueryExecutionId):
            return {"QueryExecution": {"Status": {"State": "SUCCEEDED"}}}

        async def get_query_results(self, **kw):
            meta = {"ColumnInfo": [{"Name": "total", "Type": "bigint"}]}
            rows = [{"Data": [{"VarCharValue": "total"}]}, {"Data": [{"VarCharValue": "0"}]}]
            return {"ResultSet": {"ResultSetMetadata": meta, "Rows": rows}}

    @dataclass
    class Sale:
        region: str
        id: int | None = None

    client = Athena()
    repo = QueryEngineRepository(AthenaEngine(client, database="lake"), "sales", Sale)
    for value in hostile:
        literal = athena_literal(value)
        assert literal[0] == literal[-1] == "'" and "'" not in literal[1:-1].replace("''", "")
        await repo.list(ListQuery(filters={"region": value}))
    for request in client.requests:
        assert "'" not in request["QueryString"]
        assert all(p[0] == p[-1] == "'" for p in request["ExecutionParameters"])
    assert [r["ExecutionParameters"][0] for r in client.requests[::2]] == [
        athena_literal(v) for v in hostile
    ]
