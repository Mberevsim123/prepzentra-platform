"""Email templates. All interpolated values are HTML-escaped."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any

from app.core.config import settings


def _wrap(title: str, paragraphs: list[str], action: tuple[str, str] | None = None) -> tuple[str, str]:
    text_parts = [title, ""] + paragraphs
    html_parts = [f"<h2 style='font-family:sans-serif'>{escape(title)}</h2>"]
    html_parts += [f"<p style='font-family:sans-serif'>{escape(p)}</p>" for p in paragraphs]
    if action:
        label, url = action
        text_parts += ["", f"{label}: {url}"]
        html_parts.append(
            f"<p><a href='{escape(url, quote=True)}' style='font-family:sans-serif;background:#1d4ed8;color:#fff;"
            f"padding:10px 16px;border-radius:6px;text-decoration:none'>{escape(label)}</a></p>"
        )
    footer = f"{settings.SELLER_NAME} · {settings.SELLER_EMAIL}"
    text_parts += ["", "—", footer]
    html_parts.append(f"<hr><p style='font-family:sans-serif;color:#666;font-size:12px'>{escape(footer)}</p>")
    return "\n".join(text_parts), "".join(html_parts)


def _naira(kobo: int) -> str:
    from app.core.formatting import naira

    return naira(kobo)


def _day(iso: str) -> str:
    """Nigerian time, e.g. 5 March 2027, 14:30."""
    d = datetime.fromisoformat(iso).astimezone(timezone(timedelta(hours=1)))
    return f"{d.day} {d:%B %Y, %H:%M}"


_SMS_SECURITY = {
    "account_locked": "your account was locked after repeated failed sign-ins",
    "mfa_enabled": "two-factor authentication was turned on",
    "mfa_reset_by_staff": "your two-factor authentication was reset by support",
    "roles_changed": "your account permissions were changed",
    "super_admin_signin": "the super admin account was just signed in to",
}


def render_sms(template: str, ctx: dict[str, Any]) -> str:
    """Short plain-text SMS (one 160-character segment where possible). Never includes tokens or one-time links."""
    brand = settings.SELLER_NAME
    if template == "payment_confirmation":
        return (f"{brand}: payment of {_naira(ctx['amount_kobo'])} for order {ctx['order_reference']} confirmed. "
                + ("Your exam practice is active." if ctx.get("sale_kind") == "EXAM_SUBSCRIPTION"
                   else "Your materials are in My Library."))
    if template == "refund_status":
        return (f"{brand}: your refund of {_naira(ctx['amount_kobo'])} for order {ctx['order_reference']} is "
                f"{ctx['status'].lower()}.")
    if template == "password_changed":
        return f"{brand}: your password was just changed. Not you? Reset it now and contact support."
    if template == "security_alert":
        what = _SMS_SECURITY.get(ctx.get("reason") or "", "a security change was made to your account")
        return f"{brand} security notice: {what}. Not you? Reset your password and contact support."
    raise ValueError(f"unknown SMS template {template}")


def render(template: str, ctx: dict[str, Any]) -> tuple[str, str, str]:
    fe = settings.FRONTEND_BASE_URL.rstrip("/")
    name = ctx.get("name") or "there"
    if template == "verify_email":
        subject = "Verify your PrepZendra account"
        text, html = _wrap("Welcome to PrepZendra", [f"Hi {name}, please confirm your email address. The link expires in "
                                                     f"{settings.VERIFICATION_TOKEN_HOURS} hours."],
                           ("Verify email", f"{fe}/verify-email?token={ctx['token']}"))
    elif template == "password_reset":
        subject = "Reset your PrepZendra password"
        text, html = _wrap("Password reset requested", [
            f"Hi {name}, use the link below to choose a new password. It expires in {settings.RESET_TOKEN_MINUTES} minutes.",
            "If you did not request this, you can ignore this email; your password will not change."],
            ("Reset password", f"{fe}/reset-password?token={ctx['token']}"))
    elif template == "staff_invite":
        subject = "You have been added to the PrepZentra team"
        text, html = _wrap("Welcome to the team", [
            f"Hi {name}, {ctx.get('invited_by') or 'an administrator'} has given you a staff account on PrepZentra.",
            f"Choose your password with the link below. It expires in {settings.STAFF_INVITE_HOURS} hours.",
            "After signing in you will be asked to set up two-step verification before the admin console opens."],
            ("Set your password", f"{fe}/reset-password?token={ctx['token']}"))
    elif template == "password_changed":
        subject = "Your PrepZendra password was changed"
        text, html = _wrap("Password changed", [f"Hi {name}, your password was just changed. If this was not you, reset "
                                                "your password immediately and contact support."])
    elif template == "security_alert":
        reasons = {
            "registration_attempt_existing_account": "Someone tried to register a new account with your email address.",
            "account_locked": "Your account was temporarily locked after repeated failed sign-in attempts.",
            "mfa_enabled": "Two-factor authentication was enabled on your account.",
            "roles_changed": "Your account permissions were changed by an administrator.",
            "mfa_reset_by_staff": "Two-factor authentication on your account was reset by our support team.",
            "super_admin_signin": "Someone signed in to the super administrator account"
                                  + (f" from IP address {ctx['ip']}." if ctx.get("ip") else "."),
        }
        subject = "Security notice for your PrepZendra account"
        text, html = _wrap("Security notice", [reasons.get(ctx.get("reason", ""), "A security-relevant change occurred."),
                                               "If this was not you, reset your password and contact support."])
    elif template == "order_confirmation":
        subject = f"Order {ctx['order_reference']} received"
        text, html = _wrap("Order received", [f"Hi {name}, we received your order {ctx['order_reference']} for "
                                              f"{_naira(ctx['total_kobo'])}. Complete payment to "
                                              + ("start your exam practice." if ctx.get("sale_kind") == "EXAM_SUBSCRIPTION"
                                                 else "access your materials.")])
    elif template == "payment_confirmation":
        subject = f"Payment confirmed — {ctx['order_reference']}"
        text, html = _wrap("Payment confirmed", [f"Hi {name}, your payment of {_naira(ctx['amount_kobo'])} for order "
                                                 f"{ctx['order_reference']} was verified."], ("View order", f"{fe}/account/orders"))
    elif template == "subscription_activated":
        subject = "Your exam practice subscription is confirmed"
        text, html = _wrap("Subscription confirmed", [
            f"Hi {name}, your {ctx['plan_name']} subscription runs from {_day(ctx['starts_at'])} to {_day(ctx['ends_at'])}.",
            "It does not renew by itself, and we will not charge you again unless you buy another period."])
    elif template == "subscription_expiring":
        subject = "Your exam practice subscription ends soon"
        text, html = _wrap("Subscription ending soon", [
            f"Hi {name}, your {ctx['plan_name']} subscription ends on {_day(ctx['ends_at'])}.",
            "If you renew before then, the new period starts when this one ends, so you lose no days."])
    elif template == "subscription_expired":
        subject = "Your exam practice subscription has ended"
        text, html = _wrap("Subscription ended", [
            f"Hi {name}, your {ctx['plan_name']} subscription ended on {_day(ctx['ends_at'])}.",
            "You can renew at any time. PDF materials you bought are still in your library."])
    elif template == "receipt_available":
        subject = f"Your receipt {ctx['receipt_number']}"
        text, html = _wrap("Receipt available", [f"Receipt {ctx['receipt_number']} for order {ctx['order_reference']} is "
                                                 "ready to download from your account."], ("View receipts", f"{fe}/account/receipts"))
    elif template == "download_available":
        subject = "Your materials are ready to download"
        text, html = _wrap("Downloads ready", [f"Hi {name}, your purchased materials for order {ctx['order_reference']} "
                                               "are ready."], ("Go to my library", f"{fe}/account/library"))
    elif template == "refund_status":
        subject = f"Refund update — {ctx['order_reference']}"
        text, html = _wrap("Refund update", [f"Your refund of {_naira(ctx['amount_kobo'])} for order "
                                             f"{ctx['order_reference']} is now {ctx['status'].lower()}."])
    elif template == "finance_alert":
        subject = f"[Finance alert] {ctx['kind']}"
        text, html = _wrap("Reconciliation required", [f"Case {ctx['case_id']}: {ctx['kind']}.", ctx.get("summary", "")])
    elif template == "agent_report":
        subject = f"PrepZentra agent: {str(ctx.get('subject') or 'report')[:120]}"
        body = [p for p in str(ctx.get("body") or "").split("\n") if p.strip()][:60]
        text, html = _wrap(str(ctx.get("subject") or "Agent report")[:120], body or ["(no content)"],
                           ("Open the task", f"{fe}/admin/agents/tasks/{ctx['task_id']}"))
    elif template == "agent_alert":
        subject = f"PrepZentra agents alert: {str(ctx.get('type') or 'alert')}"
        text, html = _wrap("Agent alert", [str(ctx.get("message") or ""), "Review it in the admin console."],
                           ("Open AI agents", f"{fe}/admin/agents"))
    else:
        raise ValueError(f"unknown template {template}")
    return subject, text, html
