"""Floods, slow requests and a Redis outage: the API keeps its limits and refuses cheaply."""

from __future__ import annotations

import asyncio

import pytest

from app.core import rate_limit
from app.core.config import settings
from app.core.middleware import BodySizeLimitMiddleware
from app.core.redis import get_redis, set_redis
from app.main import create_app
from tests.helpers import API


class _DeadRedis:
    def pipeline(self):
        raise ConnectionError("redis is down")


def test_login_guessing_stays_limited_when_redis_is_down(client):
    live = get_redis()
    rate_limit._fallback.clear()
    set_redis(_DeadRedis())
    try:
        codes = [client.post(API + "/auth/login", json={"email": "victim@example.com", "password": f"Wrong-guess-{i}"}).status_code
                 for i in range(12)]
    finally:
        set_redis(live)
        rate_limit._fallback.clear()
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]


def test_a_school_can_register_together_but_one_email_cannot_be_flooded(client):
    def register(n):
        return client.post(API + "/auth/register", json={"email": f"pupil{n}@example.com", "password": "Correct-Horse-42-Battery",
                                                         "full_name": "A Pupil", "accept_terms": True}).status_code
    assert [register(n) for n in range(12)] == [201] * 12  # one shared address
    codes = [client.post(API + "/auth/verify-email/resend", json={"email": "Pupil1@example.com"}).status_code for _ in range(4)]
    assert codes == [202, 202, 202, 429]


def test_flood_from_one_address_is_refused_before_any_work(client, monkeypatch):
    monkeypatch.setattr(settings, "ADDRESS_REQUESTS_PER_MINUTE", 3)
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "X-Real-IP")
    monkeypatch.setattr(rate_limit.time, "time", lambda: 1_800_000_000.0)
    with_ip = {"X-Real-IP": "203.0.113.77"}
    answers = [client.get(API + "/categories", headers=with_ip) for _ in range(5)]
    assert [r.status_code for r in answers] == [200, 200, 200, 429, 429]
    assert answers[-1].headers["retry-after"] and answers[-1].json()["error"]["code"] == "RATE_LIMITED"
    assert client.get(API + "/categories", headers={"X-Real-IP": "203.0.113.78"}).status_code == 200  # others unaffected
    assert client.get("/health/live", headers=with_ip).status_code == 200


def test_local_counters_use_bounded_memory():
    window = rate_limit.LocalWindow(max_keys=100)
    for n in range(1000):
        window.add(f"address-{n}", 60)
    assert len(window._counts) <= 100


def _drive(messages, body_seconds, monkeypatch):
    """Run the body guard over an app that reads the whole body; `messages` are (delay, chunk, more)."""
    monkeypatch.setattr(settings, "REQUEST_BODY_SECONDS", body_seconds)
    sent = []

    async def read_everything(scope, receive, send):
        while (await receive()).get("more_body"):
            pass
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    queue = iter(messages)

    async def receive():
        delay, chunk, more = next(queue)
        await asyncio.sleep(delay)
        return {"type": "http.request", "body": chunk, "more_body": more}

    async def send(message):
        sent.append(message)

    asyncio.run(BodySizeLimitMiddleware(read_everything)({"type": "http", "path": "/x", "headers": []}, receive, send))
    return sent[0]["status"]


def test_slow_body_is_cut_off(monkeypatch):
    drip = [(0.05, b"a", True)] * 100
    assert _drive(drip, 0.3, monkeypatch) == 408
    assert _drive([(0, b"a", True), (0, b"b", False)], 0.3, monkeypatch) == 200


def test_undeclared_oversized_body_is_413(client):
    def chunks():
        for _ in range(settings.MAX_REQUEST_BYTES // 65_536 + 2):
            yield b"x" * 65_536
    r = client.post(API + "/auth/login", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_production_refuses_to_start_without_a_trusted_address_header(monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "")
    with pytest.raises(RuntimeError, match="CLIENT_IP_HEADER"):
        create_app()
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "X-Real-IP")
    assert create_app().openapi_url is None  # the API map is not published in production
