import asyncio

import httpx
import pytest

from app.integrations.email.provider import EmailError, EmailMessage, HttpEmailProvider


def _message() -> EmailMessage:
    return EmailMessage(to="reader@example.com", subject="Verify your email", text="Hello", html="<p>Hello</p>",
                        idempotency_key="k-1", tags={"template": "auth.verify email"})


def test_resend_format_uses_name_value_tags_and_bearer_auth():
    body, headers = HttpEmailProvider("https://api.resend.com/emails", "re_test", "PZ <no-reply@example.com>").request(_message())
    assert body["from"] == "PZ <no-reply@example.com>" and body["to"] == ["reader@example.com"]
    assert body["tags"] == [{"name": "template", "value": "auth_verify_email"}]
    assert headers["Authorization"] == "Bearer re_test" and headers["Idempotency-Key"] == "k-1"


def test_brevo_format_uses_sender_object_and_api_key_header():
    provider = HttpEmailProvider("https://api.brevo.com/v3/smtp/email", "xkeysib-test", "PrepZentra <owner@gmail.com>",
                                 api_format="brevo")
    body, headers = provider.request(_message())
    assert body["sender"] == {"email": "owner@gmail.com", "name": "PrepZentra"}
    assert body["to"] == [{"email": "reader@example.com"}]
    assert body["htmlContent"] == "<p>Hello</p>" and body["textContent"] == "Hello"
    assert headers["api-key"] == "xkeysib-test" and "Authorization" not in headers


def test_brevo_message_id_and_permanent_rejection():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(201, json={"messageId": "<abc@smtp-relay.mailin.fr>"})
        return httpx.Response(400, json={"code": "invalid_parameter"})

    provider = HttpEmailProvider("https://api.brevo.com/v3/smtp/email", "k", "a@b.co", api_format="brevo")
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert asyncio.run(provider.send(_message())) == "<abc@smtp-relay.mailin.fr>"
    with pytest.raises(EmailError) as err:
        asyncio.run(provider.send(_message()))
    assert err.value.permanent


def test_gmail_api_refreshes_token_once_and_sends_raw_mime():
    import base64 as b64
    import json as _json

    from app.integrations.email.provider import GmailApiProvider

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if "oauth2" in str(request.url):
            assert b"grant_type=refresh_token" in request.content
            return httpx.Response(200, json={"access_token": "at-1", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer at-1"
        raw = b64.urlsafe_b64decode(_json.loads(request.content)["raw"])
        assert b"To: reader@example.com" in raw and b"Subject: Verify your email" in raw
        return httpx.Response(200, json={"id": "gmail-123"})

    provider = GmailApiProvider("cid", "secret", "rt", "PrepZentra <owner@gmail.com>")
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def twice():
        return await provider.send(_message()), await provider.send(_message())

    assert asyncio.run(twice()) == ("gmail-123", "gmail-123")
    assert sum("oauth2" in u for u in seen) == 1  # the access token is reused, not refreshed per email


def test_gmail_api_bad_refresh_token_is_retryable():
    from app.integrations.email.provider import GmailApiProvider

    provider = GmailApiProvider("cid", "secret", "revoked", "a@gmail.com")
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(400, json={"error": "invalid_grant"})))
    with pytest.raises(EmailError) as err:
        asyncio.run(provider.send(_message()))
    assert not err.value.permanent
