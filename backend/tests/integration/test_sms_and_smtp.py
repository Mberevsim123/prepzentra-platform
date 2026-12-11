"""Real-provider adapters: Gmail-style SMTP e-mail and Termii SMS, plus SMS delivery through the outbox."""

from __future__ import annotations

import smtplib

import httpx
import pytest
from sqlalchemy import select, text

from app.events.models import OutboxEvent
from app.integrations.email.provider import EmailError, EmailMessage, SmtpEmailProvider
from app.integrations.sms.provider import SmsError, SmsMessage, TermiiSmsProvider, normalise_phone
from app.modules.notifications.models import Notification
from tests.db import SessionLocal, emit_event, run
from tests.finance import catalogue, pay
from tests.helpers import PASSWORD, drain, make_customer


# ------------------------------------------------------------------------------------------------ phone numbers
@pytest.mark.parametrize("raw,expected", [
    ("08012345678", "2348012345678"),
    ("+234 801 234 5678", "2348012345678"),
    ("2348012345678", "2348012345678"),
    ("+44 7700 900123", "447700900123"),
    ("12345", None),
    ("8012345678", None),  # no country code and no trunk prefix: ambiguous, never guess
    ("", None),
    (None, None),
])
def test_normalise_phone(raw, expected):
    assert normalise_phone(raw, "234") == expected


# ------------------------------------------------------------------------------------------------ SMS via outbox
def _with_phone(client, phone: str = "0801 234 5678"):
    c = make_customer(client)
    assert c.patch("/me", {"phone": phone}).status_code == 200
    return c


def test_payment_confirmation_is_texted_once(client, mail, sms):
    (p,) = catalogue(client)
    c = _with_phone(client)
    pay(client, c, [p])
    drain()
    texts = [m for m in sms.outbox if "confirmed" in m.text]
    assert len(texts) == 1 and texts[0].to == "2348012345678"
    assert "token" not in texts[0].text.lower() and "http" not in texts[0].text
    with SessionLocal() as db:
        ev = db.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "payment.succeeded"))
    emit_event("payment.succeeded", dict(ev.payload))  # duplicate delivery of the same logical event
    drain()
    assert len([m for m in sms.outbox if "confirmed" in m.text]) == 1
    with SessionLocal() as db:
        logged = db.scalars(select(Notification).where(Notification.channel == "sms")).all()
    assert [n.status for n in logged if n.template == "payment_confirmation"] == ["SENT"]
    assert logged[0].recipient == "2348012345678"  # decrypted transparently; stored encrypted


def test_no_sms_without_a_phone_number(client, sms):
    (p,) = catalogue(client)
    pay(client, make_customer(client), [p])
    drain()
    assert sms.outbox == []


def test_sms_outage_is_retried_without_duplicating_email(client, mail, sms):
    (p,) = catalogue(client)
    c = _with_phone(client)
    sms.fail_next = 1
    pay(client, c, [p])
    drain()
    assert not any("confirmed" in m.text for m in sms.outbox)
    with SessionLocal() as db:
        db.execute(text("UPDATE outbox_events SET next_attempt_at = now() WHERE status = 'PENDING'"))
        db.commit()
    drain()
    assert len([m for m in sms.outbox if "confirmed" in m.text]) == 1
    assert sum("Payment confirmed" in m.subject for m in mail.outbox) == 1


def test_password_change_alert_is_texted(client, sms):
    c = _with_phone(client, "+2348099998888")

    r = c.post("/auth/password/change", {"current_password": PASSWORD, "new_password": "An0ther-Str0ng-Passphrase!"})
    assert r.status_code in (200, 204), r.text
    drain()
    assert any(m.to == "2348099998888" and "password was just changed" in m.text for m in sms.outbox)


# ------------------------------------------------------------------------------------------------ Termii adapter
def _termii(handler) -> TermiiSmsProvider:
    provider = TermiiSmsProvider("https://api.example.test/", "key-123", "PrepZendra", "dnd")
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return provider


def test_termii_sends_expected_request():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, json={"code": "ok", "message_id": "3017544054459182819", "message": "Successfully Sent"})

    msg_id = run(_termii(handler).send(SmsMessage(to="2348012345678", text="hi", idempotency_key="k")))
    assert msg_id == "3017544054459182819"
    assert seen["url"] == "https://api.example.test/api/sms/send"
    assert seen["body"] == {"api_key": "key-123", "to": "2348012345678", "from": "PrepZendra", "sms": "hi",
                            "type": "plain", "channel": "dnd"}


@pytest.mark.parametrize("status,permanent", [(500, False), (429, False), (401, False), (400, True)])
def test_termii_error_classification(status, permanent):
    provider = _termii(lambda r: httpx.Response(status, json={"message": "nope"}))
    with pytest.raises(SmsError) as exc:
        run(provider.send(SmsMessage(to="2348012345678", text="hi", idempotency_key="k")))
    assert exc.value.permanent is permanent


# ------------------------------------------------------------------------------------------------ SMTP adapter
class FakeSMTP:
    instances: list[FakeSMTP] = []
    fail: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.calls, self.sent = host, port, [], []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append("quit")

    def starttls(self, context=None):
        assert context is not None and context.verify_mode.name == "CERT_REQUIRED"
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user))
        if FakeSMTP.fail:
            raise FakeSMTP.fail

    def send_message(self, msg):
        self.sent.append(msg)
        return {}


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.instances, FakeSMTP.fail = [], None
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    return FakeSMTP


def _msg() -> EmailMessage:
    return EmailMessage(to="student@example.com", subject="Verify your account", text="plain body",
                        html="<p>html body</p>", idempotency_key="k", tags={"template": "verify_email"})


def test_smtp_sends_multipart_over_starttls(fake_smtp):
    provider = SmtpEmailProvider("smtp.gmail.com", 587, "me@gmail.com", "app-password", "PrepZendra <me@gmail.com>")
    msg_id = run(provider.send(_msg()))
    (conn,) = fake_smtp.instances
    assert (conn.host, conn.port) == ("smtp.gmail.com", 587)
    assert conn.calls[:2] == ["starttls", ("login", "me@gmail.com")]
    (sent,) = conn.sent
    assert sent["To"] == "student@example.com" and sent["From"] == "PrepZendra <me@gmail.com>"
    assert sent.get_body(("plain",)).get_content().strip() == "plain body"
    assert sent.get_body(("html",)).get_content().strip() == "<p>html body</p>"
    assert msg_id.endswith("@gmail.com") and sent["Message-ID"].strip("<>") == msg_id


def test_smtp_implicit_tls_skips_starttls(fake_smtp):
    run(SmtpEmailProvider("smtp.gmail.com", 465, "u", "p", "me@gmail.com", implicit_tls=True).send(_msg()))
    assert "starttls" not in fake_smtp.instances[0].calls


@pytest.mark.parametrize("error,permanent", [
    (smtplib.SMTPAuthenticationError(535, b"bad credentials"), False),
    (smtplib.SMTPRecipientsRefused({"student@example.com": (550, b"no such user")}), True),
    (smtplib.SMTPResponseException(452, b"mailbox full, try later"), False),
    (smtplib.SMTPResponseException(554, b"rejected"), True),
    (OSError("connection reset"), False),
])
def test_smtp_error_classification(fake_smtp, error, permanent):
    fake_smtp.fail = error
    with pytest.raises(EmailError) as exc:
        run(SmtpEmailProvider("smtp.gmail.com", 587, "u", "p", "me@gmail.com").send(_msg()))
    assert exc.value.permanent is permanent
    assert "p" not in str(exc.value).split()  # the password never appears in errors
