"""Payment gateway adapters (plan §12). Business services depend only on `PaymentProvider`.

Error semantics are deliberately explicit because they drive financial state:
* `ProviderTimeout`  — outcome unknown (request may or may not have been processed) → payment UNKNOWN → reconcile.
* `ProviderError`    — definite rejection (4xx) → safe to mark FAILED.
* `ProviderNotFound` — provider has no record of the reference.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.core.time import utcnow

log = get_logger(__name__)


class ProviderError(Exception):
    """Definite failure — the provider rejected the request."""


class ProviderTimeout(Exception):
    """Unknown outcome — timeout, connection reset or 5xx."""


class ProviderNotFound(ProviderError):
    pass


@dataclass
class InitResult:
    reference: str
    authorization_url: str
    access_code: str


@dataclass
class TransactionInfo:
    reference: str
    status: str            # success | failed | abandoned | pending | ongoing | reversed
    amount_kobo: int
    currency: str
    provider_id: str | None
    paid_at: datetime | None = None
    channel: str | None = None
    gateway_response: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class RefundInfo:
    provider_refund_id: str
    status: str            # pending | processing | processed | failed
    amount_kobo: int
    transaction_reference: str | None = None


class PaymentProvider(Protocol):
    name: str

    async def initialize(self, *, reference: str, amount_kobo: int, currency: str, email: str, callback_url: str,
                         metadata: dict[str, Any]) -> InitResult: ...
    async def verify(self, reference: str) -> TransactionInfo: ...
    async def refund(self, *, transaction_reference: str, amount_kobo: int, refund_reference: str) -> RefundInfo: ...
    async def fetch_refund(self, provider_refund_id: str) -> RefundInfo: ...
    async def list_transactions(self, since: datetime) -> list[TransactionInfo]: ...
    # Pure CPU (HMAC over the raw body): synchronous on purpose.
    def verify_signature(self, raw_body: bytes, signature: str | None) -> bool: ...


def _hmac512(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


class PaystackProvider:
    name = "paystack"

    def __init__(self, secret_key: str, base_url: str, timeout: float) -> None:
        self.secret_key = secret_key
        self.client = httpx.AsyncClient(base_url=base_url, timeout=timeout,
                                   headers={"Authorization": f"Bearer {secret_key}", "Content-Type": "application/json"})

    async def _request(self, method: str, path: str, **kw: Any) -> dict[str, Any]:
        try:
            resp = await self.client.request(method, path, **kw)
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
            log.warning("paystack_unknown_outcome", path=path, error=type(exc).__name__)
            raise ProviderTimeout(type(exc).__name__) from exc
        if resp.status_code >= 500 or resp.status_code == 429:
            raise ProviderTimeout(f"status {resp.status_code}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise ProviderTimeout("invalid JSON from provider") from exc
        if resp.status_code == 404 or (resp.status_code == 400 and "not found" in str(body.get("message", "")).lower()):
            raise ProviderNotFound(body.get("message", "not found"))
        if resp.status_code >= 400 or not body.get("status"):
            raise ProviderError(str(body.get("message", f"status {resp.status_code}"))[:300])
        return body.get("data") or {}

    async def initialize(self, *, reference: str, amount_kobo: int, currency: str, email: str, callback_url: str,
                         metadata: dict[str, Any]) -> InitResult:
        data = await self._request("POST", "/transaction/initialize", json={
            "reference": reference, "amount": amount_kobo, "currency": currency, "email": email,
            "callback_url": callback_url, "metadata": metadata, "channels": ["card", "bank", "ussd", "bank_transfer"],
        })
        return InitResult(reference=data["reference"], authorization_url=data["authorization_url"],
                          access_code=data["access_code"])

    @staticmethod
    def _tx(data: dict[str, Any]) -> TransactionInfo:
        return TransactionInfo(reference=data.get("reference", ""), status=str(data.get("status", "")).lower(),
                               amount_kobo=int(data.get("amount", 0)), currency=str(data.get("currency", "")).upper(),
                               provider_id=str(data["id"]) if data.get("id") is not None else None,
                               paid_at=_parse_dt(data.get("paid_at") or data.get("paidAt")),
                               channel=data.get("channel"), gateway_response=data.get("gateway_response"), raw={})

    async def verify(self, reference: str) -> TransactionInfo:
        return self._tx(await self._request("GET", f"/transaction/verify/{quote(reference, safe='')}"))

    async def refund(self, *, transaction_reference: str, amount_kobo: int, refund_reference: str) -> RefundInfo:
        data = await self._request("POST", "/refund", json={"transaction": transaction_reference, "amount": amount_kobo,
                                                      "merchant_note": refund_reference})
        return RefundInfo(provider_refund_id=str(data.get("id")), status=str(data.get("status", "pending")).lower(),
                          amount_kobo=int(data.get("amount", amount_kobo)), transaction_reference=transaction_reference)

    async def fetch_refund(self, provider_refund_id: str) -> RefundInfo:
        data = await self._request("GET", f"/refund/{provider_refund_id}")
        tx = data.get("transaction") or {}
        return RefundInfo(provider_refund_id=str(data.get("id")), status=str(data.get("status", "")).lower(),
                          amount_kobo=int(data.get("amount", 0)),
                          transaction_reference=tx.get("reference") if isinstance(tx, dict) else None)

    async def list_transactions(self, since: datetime) -> list[TransactionInfo]:
        out: list[TransactionInfo] = []
        for page in range(1, 21):
            # Routed through _request so network errors, 5xx/429 and malformed JSON surface as ProviderTimeout /
            # ProviderError instead of raw httpx exceptions escaping the reconciliation job.
            items = await self._request("GET", "/transaction", params={"from": since.isoformat(), "perPage": 100,
                                                                 "page": page, "status": "success"})
            if not isinstance(items, list):
                raise ProviderError("unexpected transaction list shape")
            out.extend(self._tx(i) for i in items if isinstance(i, dict))
            if len(items) < 100:
                break
        return out

    def verify_signature(self, raw_body: bytes, signature: str | None) -> bool:
        if not signature:
            return False
        return hmac.compare_digest(_hmac512(self.secret_key, raw_body), signature.strip().lower())


class FakePaystack:
    """Deterministic in-memory Paystack used for development and the automated test suite."""

    name = "paystack"

    def __init__(self, secret_key: str | None = None) -> None:
        self.secret_key = secret_key or settings.PAYSTACK_SECRET_KEY
        self.transactions: dict[str, dict[str, Any]] = {}
        self.refunds: dict[str, dict[str, Any]] = {}
        self.initialize_calls = 0
        self.timeout_next_initialize = 0     # registers the transaction, then "times out"
        self.fail_next_initialize = 0        # definite rejection
        self.timeout_next_verify = 0
        self.timeout_next_refund = 0
        self.fail_next_refund = 0

    # ----- provider protocol
    async def initialize(self, *, reference: str, amount_kobo: int, currency: str, email: str, callback_url: str,
                         metadata: dict[str, Any]) -> InitResult:
        self.initialize_calls += 1
        if self.fail_next_initialize:
            self.fail_next_initialize -= 1
            raise ProviderError("Invalid key or merchant configuration")
        if reference in self.transactions:
            raise ProviderError("Duplicate Transaction Reference")
        self.transactions[reference] = {"reference": reference, "amount": amount_kobo, "currency": currency,
                                        "email": email, "status": "pending", "id": str(uuid.uuid4().int)[:10],
                                        "paid_at": None, "created_at": utcnow()}
        if self.timeout_next_initialize:
            self.timeout_next_initialize -= 1
            raise ProviderTimeout("ReadTimeout")
        return InitResult(reference=reference, authorization_url=f"https://checkout.paystack.test/{reference}",
                          access_code=f"ac_{reference[-8:]}")

    async def verify(self, reference: str) -> TransactionInfo:
        if self.timeout_next_verify:
            self.timeout_next_verify -= 1
            raise ProviderTimeout("ReadTimeout")
        tx = self.transactions.get(reference)
        if tx is None:
            raise ProviderNotFound("Transaction reference not found")
        return TransactionInfo(reference=reference, status=tx["status"], amount_kobo=tx["amount"],
                               currency=tx["currency"], provider_id=tx["id"], paid_at=tx["paid_at"], channel="card")

    async def refund(self, *, transaction_reference: str, amount_kobo: int, refund_reference: str) -> RefundInfo:
        if self.fail_next_refund:
            self.fail_next_refund -= 1
            raise ProviderError("Transaction has been fully reversed")
        rid = str(uuid.uuid4().int)[:9]
        self.refunds[rid] = {"id": rid, "transaction": transaction_reference, "amount": amount_kobo, "status": "pending",
                             "merchant_note": refund_reference}
        if self.timeout_next_refund:
            self.timeout_next_refund -= 1
            raise ProviderTimeout("ReadTimeout")
        return RefundInfo(provider_refund_id=rid, status="pending", amount_kobo=amount_kobo,
                          transaction_reference=transaction_reference)

    async def fetch_refund(self, provider_refund_id: str) -> RefundInfo:
        r = self.refunds.get(provider_refund_id)
        if r is None:
            raise ProviderNotFound("Refund not found")
        return RefundInfo(provider_refund_id=r["id"], status=r["status"], amount_kobo=r["amount"],
                          transaction_reference=r["transaction"])

    async def list_transactions(self, since: datetime) -> list[TransactionInfo]:
        return [await self.verify(ref) for ref, tx in self.transactions.items() if tx["created_at"] >= since]

    def verify_signature(self, raw_body: bytes, signature: str | None) -> bool:
        return bool(signature) and hmac.compare_digest(_hmac512(self.secret_key, raw_body), (signature or "").lower())

    # ----- test/dev helpers (simulate the customer and Paystack)
    def sign(self, body: bytes) -> str:
        return _hmac512(self.secret_key, body)

    def settle(self, reference: str, *, status: str = "success", amount_kobo: int | None = None,
               currency: str | None = None) -> tuple[bytes, str]:
        """Customer completes (or fails) checkout. Returns a signed charge webhook (body, signature)."""
        tx = self.transactions[reference]
        tx["status"] = status
        if amount_kobo is not None:
            tx["amount"] = amount_kobo
        if currency is not None:
            tx["currency"] = currency
        if status == "success":
            tx["paid_at"] = utcnow()
        event = "charge.success" if status == "success" else "charge.failed"
        body = json.dumps({"event": event, "data": {"id": int(tx["id"]), "reference": reference, "status": status,
                                                     "amount": tx["amount"], "currency": tx["currency"],
                                                     "paid_at": tx["paid_at"].isoformat() if tx["paid_at"] else None,
                                                     "customer": {"email": tx["email"]}}}).encode()
        return body, self.sign(body)

    def complete_refund(self, provider_refund_id: str, status: str = "processed") -> tuple[bytes, str]:
        r = self.refunds[provider_refund_id]
        r["status"] = status
        event = "refund.processed" if status == "processed" else "refund.failed"
        body = json.dumps({"event": event, "data": {"id": int(r["id"]), "status": status, "amount": r["amount"],
                                                     "transaction_reference": r["transaction"],
                                                     "refund_reference": r["merchant_note"]}}).encode()
        return body, self.sign(body)


_provider: PaymentProvider | None = None


def get_payment_provider() -> PaymentProvider:
    global _provider
    if _provider is None:
        if settings.PAYMENT_PROVIDER == "paystack":
            _provider = PaystackProvider(settings.PAYSTACK_SECRET_KEY, settings.PAYSTACK_BASE_URL,
                                         settings.PAYSTACK_TIMEOUT_SECONDS)
        else:
            _provider = FakePaystack()
    return _provider


def set_payment_provider(provider: PaymentProvider | None) -> None:
    global _provider
    _provider = provider
