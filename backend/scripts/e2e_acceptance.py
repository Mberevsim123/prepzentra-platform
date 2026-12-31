"""API acceptance test against a *running* deployment (staging rehearsal, Sprint 6).

Exercises the full business workflow over real HTTP with separate API, worker and payment-sandbox processes:
staff MFA → catalogue publication through the real file pipeline → recruitment post → customer purchase via the
Paystack adapter → webhook → worker verification → receipt PDF → watermarked download → maker-checker refund.
Then the same for an examination subscription, checking that it and PDF packs never unlock each other.

Usage: BASE_URL=http://127.0.0.1:8000 PAYSTACK_MOCK=http://127.0.0.1:8099 python scripts/e2e_acceptance.py
Accounts are created beforehand with `python -m app.cli create-user` (see docs/runbooks/acceptance.md).
"""

from __future__ import annotations

import io
import os
import sys
import time
import uuid

import httpx
import pyotp

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000")
MOCK = os.environ.get("PAYSTACK_MOCK", "http://127.0.0.1:8099")
PW = os.environ.get("PZ_NEW_PASSWORD", "Acceptance-Pass-2026!")
API = f"{BASE}/api/v1"
results: list[tuple[str, bool]] = []


def check(name: str, cond: bool) -> None:
    results.append((name, bool(cond)))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        summary()
        sys.exit(1)


def summary() -> None:
    ok = sum(1 for _, c in results if c)
    print(f"\n{ok}/{len(results)} acceptance checks passed")


def login(email: str) -> httpx.Client:
    c = httpx.Client(base_url=API, timeout=30)
    r = c.post("/auth/login", json={"email": email, "password": PW, "client": "api"})
    r.raise_for_status()
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return c


def staff(email: str) -> httpx.Client:
    c = login(email)
    secret = c.post("/auth/mfa/enroll").json()["secret"]
    r = c.post("/auth/mfa/confirm", json={"code": pyotp.TOTP(secret).now()})
    r.raise_for_status()
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return c


def idem() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def wait(fn, timeout: float = 60.0, every: float = 1.0):  # type: ignore[no-untyped-def]
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return None


def make_pdf() -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i in range(4):
        c.drawString(72, 760, f"JAMB Use of English — practice set page {i + 1}")
        c.showPage()
    c.save()
    return buf.getvalue()


def settle(payment: dict) -> int:
    return httpx.post(f"{MOCK}/__control/settle/{payment['reference']}", timeout=20).json()["webhook_status"]


def exam_subscription(maker: httpx.Client, checker: httpx.Client) -> None:
    """Plan → checkout → verified activation → access → receipt → refund ends access."""
    owner, cust = login("owner@acceptance.example.com"), login("candidate@acceptance.example.com")
    exams = {e["body"]: e["examination_id"] for e in httpx.get(f"{API}/practice/catalogue").json()}
    check("JAMB, WAEC and NECO are listed", set(exams) == {"JAMB", "WAEC", "NECO"})
    plans = "/admin/exam-subscription-plans"
    plan = owner.post(plans, json={"name": f"JAMB {uuid.uuid4().hex[:4]}", "price_kobo": 150_000, "duration_days": 30,
                                   "scope_kind": "SELECTED", "examination_ids": [exams["JAMB"]]}).json()
    public = [p["id"] for p in httpx.get(f"{API}/exam-subscription-plans").json()]
    check("a draft plan is not on sale", plan["id"] not in public)
    owner.post(f"{plans}/{plan['id']}/approve").raise_for_status()

    def access() -> dict[str, bool]:
        return {a["code"]: a["has_access"] for a in cust.get("/me/exam-access").json()}

    codes = {e["body"]: e["code"] for e in httpx.get(f"{API}/practice/catalogue").json()}
    order = cust.post("/exam-subscriptions/checkout", json={"plan_id": plan["id"]}, headers=idem()).json()
    payment = cust.post(f"/orders/{order['id']}/payments", headers=idem()).json()
    check("no examination access before payment", not any(access().values()))
    check("subscription webhook acknowledged", settle(payment) == 200)
    check("worker activated the subscription after verification", bool(wait(lambda: access()[codes["JAMB"]])))
    check("a JAMB plan does not open WAEC or NECO", not access()[codes["WAEC"]] and not access()[codes["NECO"]])
    check("a subscription unlocks no PDF pack", cust.get("/me/entitlements").json()["items"] == [])
    rec = wait(lambda: (items := cust.get("/me/receipts").json()["items"]) and items[0]["download_available"] and items[0])
    check("subscription receipt PDF issued", bool(rec) and
          cust.get(f"/receipts/{rec['id']}/download").content.startswith(b"%PDF"))
    before = set(httpx.get(f"{MOCK}/__control/refunds").json())
    ref = maker.post(f"/payments/{payment['id']}/refunds", json={"reason": "Acceptance refund"}, headers=idem()).json()
    checker.post("/admin/refunds", json={"refund_id": ref["id"], "decision": "APPROVE"}, headers=idem()).raise_for_status()
    rid = (set(httpx.get(f"{MOCK}/__control/refunds").json()) - before).pop()
    httpx.post(f"{MOCK}/__control/refund/{rid}/processed", timeout=20)
    check("a full refund ends examination access", bool(wait(lambda: not any(access().values()))))


def main() -> None:
    r = httpx.get(f"{BASE}/health/ready", timeout=10)
    check("readiness probe reports ready", r.status_code == 200 and r.json()["status"] == "ready")
    editor, publisher = staff("editor@acceptance.example.com"), staff("publisher@acceptance.example.com")
    maker, checker = staff("finance1@acceptance.example.com"), staff("finance2@acceptance.example.com")
    check("staff MFA enrolment rotates to MFA-verified sessions", editor.get("/admin/products").status_code == 200)

    cat = publisher.post("/admin/categories", json={"name": f"JAMB {uuid.uuid4().hex[:4]}"}).json()
    p = editor.post("/admin/products", json={"title": f"JAMB Use of English {uuid.uuid4().hex[:4]}",
                                            "price_kobo": 300_000, "exam_type": "JAMB", "category_id": cat["id"],
                                            "summary": "Full practice set with answers"}).json()
    up = editor.post("/admin/files/uploads", data={"product_id": p["id"]},
                     files={"file": ("english.pdf", make_pdf(), "application/pdf")})
    check("upload accepted (scanned at once, or held for the worker)",
          up.status_code == 202 and up.json()["status"] in ("QUARANTINED", "READY"))
    f = wait(lambda: (x := editor.get(f"/admin/files/{up.json()['id']}").json())["status"] == "READY" and x)
    check("worker scanned and sanitised the file", bool(f) and f["scan_status"] == "CLEAN")
    rights = editor.post(f"/admin/products/{p['id']}/rights", json={"rights_holder": "Acceptance Authors",
                                                                    "licence_type": "OWNED",
                                                                    "evidence_reference": "ACC-001"}).json()
    publisher.post(f"/admin/rights/{rights['id']}/review", json={"decision": "APPROVED"}).raise_for_status()
    publisher.post(f"/admin/files/{f['id']}/publish").raise_for_status()
    pub = publisher.post(f"/admin/products/{p['id']}/publish")
    check("product published after rights + file approval", pub.status_code == 200)
    check("public catalogue lists the product",
          httpx.get(f"{API}/products", params={"q": "English"}).json()["total"] >= 1)

    job = editor.post("/admin/jobs", json={"title": "Graduate Trainee — Acceptance Bank", "summary": "Banking role",
                                          "external_application_url": "https://careers.example.ng/apply",
                                          "state": "Lagos"}).json()
    publisher.post(f"/admin/jobs/{job['id']}/publish").raise_for_status()
    check("recruitment post publicly searchable",
          httpx.get(f"{API}/search", params={"q": "trainee", "type": "jobs"}).json()["total"] >= 1)

    cust = login("customer@acceptance.example.com")
    cust.post("/cart/items", json={"product_id": p["id"]}).raise_for_status()
    k = idem()
    o1 = cust.post("/checkout", json={}, headers=k)
    o2 = cust.post("/checkout", json={}, headers=k)
    check("checkout idempotent replay", o1.status_code == 201 and o2.headers.get("idempotent-replayed") == "true")
    order = o1.json()
    pay = cust.post(f"/orders/{order['id']}/payments", headers=idem())
    check("payment initialised through the Paystack adapter", pay.status_code == 201 and
          pay.json()["authorization_url"].startswith("https://checkout.paystack.com/"))
    payment = pay.json()
    check("browser callback alone does not mark the order paid",
          cust.get(f"/orders/{order['id']}").json()["status"] == "PENDING_PAYMENT")
    settled = httpx.post(f"{MOCK}/__control/settle/{payment['reference']}", timeout=20).json()
    check("signed webhook acknowledged", settled["webhook_status"] == 200)
    paid = wait(lambda: cust.get(f"/orders/{order['id']}").json()["status"] == "PAID")
    check("worker verified the transaction server-to-server and marked the order PAID", bool(paid))
    rec = wait(lambda: (items := cust.get("/me/receipts").json()["items"]) and items[0]["download_available"] and items[0])
    check("receipt issued and PDF generated", bool(rec) and rec["receipt_number"].isdigit())
    pdf = cust.get(f"/receipts/{rec['id']}/download")
    check("receipt PDF downloadable by owner", pdf.status_code == 200 and pdf.content.startswith(b"%PDF"))
    ent = wait(lambda: (items := cust.get("/me/entitlements").json()["items"]) and items[0]["ready"] and items[0])
    check("entitlement ready (watermarked copy prepared)", bool(ent))
    token = cust.post(f"/entitlements/{ent['id']}/grants").json()["token"]
    dl = cust.post("/downloads/redeem", json={"token": token})
    check("a PDF pack opens no examination", not any(a["has_access"] for a in cust.get("/me/exam-access").json()))
    check("watermarked download streamed", dl.status_code == 200 and dl.content.startswith(b"%PDF"))
    check("download grant is single-use", cust.post("/downloads/redeem", json={"token": token}).status_code == 409)

    ref = maker.post(f"/payments/{payment['id']}/refunds", json={"reason": "Acceptance refund"}, headers=idem()).json()
    self_ok = maker.post("/admin/refunds", json={"refund_id": ref["id"], "decision": "APPROVE"}, headers=idem())
    check("maker-checker blocks self-approval", self_ok.status_code == 403)
    ok = checker.post("/admin/refunds", json={"refund_id": ref["id"], "decision": "APPROVE"}, headers=idem())
    check("second finance officer approves refund", ok.status_code == 200 and ok.json()["status"] == "PROCESSING")
    rid = next(iter(httpx.get(f"{MOCK}/__control/refunds").json()))
    httpx.post(f"{MOCK}/__control/refund/{rid}/processed", timeout=20)
    refunded = wait(lambda: cust.get(f"/orders/{order['id']}").json()["status"] == "REFUNDED")
    check("refund confirmed by provider; order REFUNDED", bool(refunded))
    check("access revoked after full refund",
          cust.post(f"/entitlements/{ent['id']}/grants").status_code == 403)
    rep = checker.get("/admin/reports").json()
    check("finance report reflects gross and refunded totals", rep["gross_kobo"] >= 300_000 and rep["refunded_kobo"] >= 300_000)
    exam_subscription(maker, checker)
    summary()


if __name__ == "__main__":
    main()
