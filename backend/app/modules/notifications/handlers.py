"""Outbox consumers that turn domain events into transactional email (plan §16.4)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decrypt_field
from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.modules.identity import service as identity
from app.modules.notifications.service import send_email

_TOKEN_CONTEXT = "outbox.token"  # must match identity.service's encrypt_field context (AES-GCM AAD)


def _user(db: Session, user_id: str) -> identity.Contact | None:
    return identity.get_contact(db, uuid.UUID(str(user_id)))


@handles("user.registered")
def on_user_registered(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user is None or user.verified:
        return
    send_email(db, template="verify_email", recipient=user.email, user_id=user.user_id, dedupe_key=f"verify:{ev.id}",
               context={"name": user.full_name, "token": decrypt_field(p["token_enc"], _TOKEN_CONTEXT)})


@handles("user.password_reset_requested")
def on_reset_requested(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user is None:
        return
    send_email(db, template="password_reset", recipient=user.email, user_id=user.user_id, dedupe_key=f"reset:{ev.id}",
               context={"name": user.full_name, "token": decrypt_field(p["token_enc"], _TOKEN_CONTEXT)})


@handles("user.password_changed")
def on_password_changed(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user:
        send_email(db, template="password_changed", recipient=user.email, user_id=user.user_id,
                   dedupe_key=f"pwchanged:{ev.id}", context={"name": user.full_name})


@handles("user.security_alert")
def on_security_alert(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user:
        send_email(db, template="security_alert", recipient=user.email, user_id=user.user_id,
                   dedupe_key=f"secalert:{ev.id}", context={"reason": p.get("reason")})


@handles("order.created")
def on_order_created(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user:
        send_email(db, template="order_confirmation", recipient=user.email, user_id=user.user_id,
                   dedupe_key=f"order_created:{p['order_id']}",
                   context={"name": user.full_name, "order_reference": p["order_reference"], "total_kobo": p["total_kobo"]})


@handles("payment.succeeded")
def on_payment_succeeded(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user:
        send_email(db, template="payment_confirmation", recipient=user.email, user_id=user.user_id,
                   dedupe_key=f"payment_ok:{p['payment_id']}",
                   context={"name": user.full_name, "order_reference": p["order_reference"], "amount_kobo": p["amount_kobo"]})


@handles("receipt.generated")
def on_receipt_generated(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user:
        send_email(db, template="receipt_available", recipient=user.email, user_id=user.user_id,
                   dedupe_key=f"receipt:{p['receipt_id']}",
                   context={"receipt_number": p["receipt_number"], "order_reference": p["order_reference"]})


@handles("download.available")
def on_download_available(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user:
        send_email(db, template="download_available", recipient=user.email, user_id=user.user_id,
                   dedupe_key=f"download_ready:{p['order_id']}",
                   context={"name": user.full_name, "order_reference": p["order_reference"]})


@handles("refund.completed", "refund.failed")
def on_refund_status(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    user = _user(db, p["user_id"])
    if user:
        send_email(db, template="refund_status", recipient=user.email, user_id=user.user_id,
                   dedupe_key=f"refund:{p['refund_id']}:{p['status']}",
                   context={"order_reference": p["order_reference"], "amount_kobo": p["amount_kobo"], "status": p["status"]})


@handles("payment.reconciliation_required")
def on_reconciliation_required(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    send_email(db, template="finance_alert", recipient=settings.FINANCE_ALERT_EMAIL,
               dedupe_key=f"finance_alert:{p['case_id']}",
               context={"case_id": p["case_id"], "kind": p["kind"], "summary": p.get("summary", "")})
