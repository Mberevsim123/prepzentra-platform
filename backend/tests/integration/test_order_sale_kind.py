from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.core.exceptions import Conflict
from app.integrations.payment.provider import TransactionInfo
from app.modules.commerce.models import Order
from app.modules.fulfilment.models import Entitlement
from app.modules.payments import service as payments
from app.modules.payments.models import Payment, Refund
from app.modules.receipts.models import Receipt
from tests.db import SessionLocal, run_db
from tests.finance import catalogue, checkout, key, pay, start_payment
from tests.helpers import make_customer


def set_kind(order_id, kind):
    with SessionLocal() as db:
        order = db.get(Order, uuid.UUID(order_id))
        order.sale_kind = kind
        db.commit()


def test_existing_orders_are_digital_and_a_subscription_order_without_a_plan_cannot_be_paid(client):
    (product,) = catalogue(client)
    customer = make_customer(client)
    order = checkout(customer, [product])
    assert order["sale_kind"] == "DIGITAL_PRODUCT"
    set_kind(order["id"], "EXAM_SUBSCRIPTION")
    response = customer.post(f"/orders/{order['id']}/payments", idem=key())
    assert response.status_code == 409 and response.json()["error"]["code"] == "ORDER_KIND_UNSUPPORTED"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Payment)) == 0


def test_subscription_kind_cannot_use_pdf_settlement_or_manual_grant(client):
    (product,) = catalogue(client)
    customer = make_customer(client)
    order = checkout(customer, [product])
    payment = start_payment(customer, order["id"])
    set_kind(order["id"], "EXAM_SUBSCRIPTION")
    info = TransactionInfo(
        reference=payment["reference"],
        status="success",
        amount_kobo=order["total_kobo"],
        currency="NGN",
        provider_id="synthetic",
    )
    with pytest.raises(Conflict, match="order type"):
        run_db(lambda db: payments.confirm_payment(db, uuid.UUID(payment["id"]), info))
    with pytest.raises(Conflict, match="order type"):
        run_db(
            lambda db: payments.admin_grant_order_access(db, customer.user_id, uuid.UUID(order["id"]), "test")
        )
    with SessionLocal() as db:
        saved = db.get(Payment, uuid.UUID(payment["id"]))
        assert saved.status == "PENDING" and not saved.allocated
        assert db.scalar(select(func.count()).select_from(Entitlement)) == 0
        assert db.scalar(select(func.count()).select_from(Receipt)) == 0


def test_subscription_kind_cannot_use_pdf_refund_or_manual_completion(client):
    (product,) = catalogue(client)
    customer = make_customer(client)
    order, payment = pay(client, customer, [product])
    set_kind(order["id"], "EXAM_SUBSCRIPTION")
    with pytest.raises(Conflict, match="order type"):
        run_db(
            lambda db: payments.request_refund(
                db, customer.user_id, uuid.UUID(payment["id"]), None, "test refund", True
            )
        )
    with pytest.raises(Conflict, match="order type"):
        run_db(
            lambda db: payments.admin_complete_order(
                db, customer.user_id, uuid.UUID(order["id"]), manual=True, note="test note", allow_manual=True
            )
        )
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Refund)) == 0
