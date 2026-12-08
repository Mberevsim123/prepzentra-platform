"""Paystack-compatible sandbox server for staging rehearsals and API acceptance testing.

Run:  PAYSTACK_SECRET_KEY=sk_test_x WEBHOOK_URL=http://127.0.0.1:8000/api/v1/webhooks/paystack \
      uvicorn scripts.mock_paystack:app --port 8099
Then point the API at it with PAYMENT_PROVIDER=paystack PAYSTACK_BASE_URL=http://127.0.0.1:8099 — this exercises
the real `PaystackProvider` HTTP adapter end to end. `POST /__control/settle/{reference}` simulates the customer
paying on the hosted checkout page and delivers a signed `charge.success` webhook.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from datetime import UTC, datetime

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

SECRET = os.environ.get("PAYSTACK_SECRET_KEY", "sk_test_mock")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "http://127.0.0.1:8000/api/v1/webhooks/paystack")
app = FastAPI(title="mock-paystack")
TX: dict[str, dict] = {}
REFUNDS: dict[str, dict] = {}


class _Fail(Exception):
    def __init__(self, status: int, message: str) -> None:
        self.status, self.message = status, message


@app.exception_handler(_Fail)
async def _fail(_: Request, exc: _Fail) -> JSONResponse:
    return JSONResponse({"status": False, "message": exc.message}, status_code=exc.status)


def _auth(authorization: str | None) -> None:
    if authorization != f"Bearer {SECRET}":
        raise _Fail(401, "Invalid key")


def _ok(data: dict | list) -> dict:
    return {"status": True, "message": "ok", "data": data}


def _send(event: str, data: dict) -> int:
    body = json.dumps({"event": event, "data": data}).encode()
    sig = hmac.new(SECRET.encode(), body, hashlib.sha512).hexdigest()
    return httpx.post(WEBHOOK_URL, content=body, headers={"x-paystack-signature": sig,
                                                          "Content-Type": "application/json"}, timeout=10).status_code


@app.post("/transaction/initialize")
async def initialize(request: Request, authorization: str | None = Header(None)) -> dict:
    _auth(authorization)
    body = await request.json()
    ref = body["reference"]
    if ref in TX:
        raise _Fail(400, "Duplicate Transaction Reference")
    TX[ref] = {"id": secrets.randbelow(9 * 10**9) + 10**9, "reference": ref, "amount": body["amount"], "currency": body["currency"],
               "status": "abandoned", "paid_at": None, "channel": None, "created_at": datetime.now(UTC).isoformat(),
               "customer": {"email": body["email"]}}
    return _ok({"authorization_url": f"https://checkout.paystack.com/mock-{ref}", "access_code": f"ac-{ref[-6:]}",
                "reference": ref})


@app.get("/transaction/verify/{reference}")
def verify(reference: str, authorization: str | None = Header(None)) -> dict:
    _auth(authorization)
    if reference not in TX:
        raise _Fail(400, "Transaction reference not found")
    return _ok(TX[reference])


@app.get("/transaction")
def list_transactions(authorization: str | None = Header(None)) -> dict:
    _auth(authorization)
    return _ok(list(TX.values()))


@app.post("/refund")
async def refund(request: Request, authorization: str | None = Header(None)) -> dict:
    _auth(authorization)
    body = await request.json()
    rid = str(secrets.randbelow(9 * 10**8) + 10**8)
    REFUNDS[rid] = {"id": rid, "status": "pending", "amount": body["amount"],
                    "transaction": {"reference": body["transaction"]}, "merchant_note": body.get("merchant_note")}
    return _ok(REFUNDS[rid])


@app.get("/refund/{rid}")
def get_refund(rid: str, authorization: str | None = Header(None)) -> dict:
    _auth(authorization)
    if rid not in REFUNDS:
        raise _Fail(404, "Refund not found")
    return _ok(REFUNDS[rid])


@app.post("/__control/settle/{reference}")
def settle(reference: str) -> dict:
    tx = TX[reference]
    tx.update(status="success", paid_at=datetime.now(UTC).isoformat(), channel="card")
    code = _send("charge.success", tx)
    return {"webhook_status": code}


@app.post("/__control/refund/{rid}/{status}")
def finish_refund(rid: str, status: str) -> dict:
    r = REFUNDS[rid]
    r["status"] = status
    code = _send(f"refund.{status}", {"id": int(rid), "status": status, "amount": r["amount"],
                                      "transaction_reference": r["transaction"]["reference"],
                                      "refund_reference": r["merchant_note"]})
    return {"webhook_status": code}


@app.get("/__control/refunds")
def refunds() -> dict:
    return REFUNDS
