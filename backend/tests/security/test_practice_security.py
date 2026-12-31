"""Phase 5: attempts to practise without paying, read other people's work, extract answers, copy the bank or cheat."""

from __future__ import annotations

import json
import uuid

import pytest

from app.core.config import settings
from app.core.redis import set_redis
from tests.helpers import make_customer, make_staff
from tests.practice import P, begin, build_bank, look, session_size, subscriber
from tests.question_ai import sql
from tests.subscriptions import make_plan


@pytest.fixture
def owner(client):
    return make_staff(client, ["super_admin"])


@pytest.fixture
def bank():
    found = build_bank({"Algebra": 6, "Geometry": 6}, paper=3)
    session_size(5)
    return found


@pytest.fixture
def ada(client, owner, bank):
    return subscriber(client, owner)


def every_call(bank, session_id, question_id):
    """Each candidate route once: (method, path, body)."""
    s = f"{P}/sessions/{session_id}"
    pick = {"examination_id": bank["examination_id"], "subject_id": bank["subject_id"]}
    return [
        ("GET", f"{P}/examinations", None),
        ("GET", f"{P}/examinations/{bank['examination_id']}/subjects/{bank['subject_id']}", None),
        ("POST", f"{P}/sessions", pick),
        ("GET", f"{P}/sessions", None),
        ("GET", s, None),
        ("GET", f"{s}/questions/1", None),
        ("PUT", f"{s}/questions/1/answer", {"option": "A"}),
        ("POST", f"{s}/finish", None),
        ("PUT", f"{P}/bookmarks/{question_id}", None),
        ("DELETE", f"{P}/bookmarks/{question_id}", None),
        ("GET", f"{P}/bookmarks?examination_id={bank['examination_id']}&subject_id={bank['subject_id']}", None),
        ("GET", f"{P}/progress/{bank['examination_id']}", None),
        ("GET", f"{P}/progress/{bank['examination_id']}/{bank['subject_id']}", None),
        ("POST", f"{P}/questions/{question_id}/reports", {"reason": "UNCLEAR"}),
    ]


def call(client, method, path, body=None, headers=None):
    return client.request(method, settings.API_PREFIX + path, json=body, headers=headers or {})


def bearer(user):
    return {"Authorization": f"Bearer {user.token}"}


def test_the_list_above_covers_every_candidate_route(client, bank):
    from app.modules.practice.router import router

    declared = {(m, r.path) for r in router.routes for m in r.methods}
    assert len(every_call(bank, "x", "y")) == len(declared), sorted(declared)


def test_no_route_works_without_signing_in(client, bank):
    for method, path, body in every_call(bank, uuid.uuid4(), uuid.uuid4()):
        assert call(client, method, path, body).status_code == 401, path


def test_a_suspended_account_is_stopped_mid_session(client, ada, bank):
    s = begin(ada, bank)
    sql("UPDATE users SET status = 'SUSPENDED' WHERE id = (SELECT user_id FROM practice_sessions WHERE id = :i)", i=s["id"])
    for method, path, body in every_call(bank, s["id"], uuid.uuid4()):
        assert call(client, method, path, body, bearer(ada)).status_code == 401, path


def test_revoking_a_subscription_stops_the_running_session(client, ada, bank):
    s = begin(ada, bank)
    look(ada, s, 1)
    sql("UPDATE exam_subscriptions SET status = 'REVOKED', revoked_at = now(), revoke_reason = 'test'")
    assert look(ada, s, 1, 403)["error"]["code"] == "SUBSCRIPTION_REQUIRED"
    assert ada.put(f"{P}/sessions/{s['id']}/questions/1/answer", {"option": "A"}).status_code == 403


def test_another_subscriber_cannot_touch_a_session(client, owner, ada, bank):
    s = begin(ada, bank)
    eve = subscriber(client, owner)
    base = f"{P}/sessions/{s['id']}"
    for r in (eve.get(base), eve.get(f"{base}/questions/1"), eve.put(f"{base}/questions/1/answer", {"option": "A"}),
              eve.post(f"{base}/finish")):
        assert r.status_code == 404 and s["id"] not in r.text
    assert eve.get(f"{P}/sessions").json()["items"] == []
    assert sql("SELECT count(*) FROM practice_items WHERE chosen_option IS NOT NULL")[0][0] == 0
    assert ada.get(base).json()["status"] == "ACTIVE"


def test_unseen_questions_cannot_be_bookmarked_or_reported(client, ada, bank):
    begin(ada, bank, size=1)
    seen = str(sql("SELECT question_id FROM practice_items")[0][0])
    other = str(sql("SELECT id FROM questions WHERE status = 'PUBLISHED' AND id <> :i LIMIT 1", i=seen)[0][0])
    assert ada.put(f"{P}/bookmarks/{seen}").status_code < 300
    assert ada.put(f"{P}/bookmarks/{other}").status_code == 404
    assert ada.post(f"{P}/questions/{other}/reports", {"reason": "UNCLEAR"}).status_code == 404


@pytest.mark.parametrize("mode", ["LEARNING", "MOCK"])
def test_no_unanswered_response_carries_the_answer(ada, bank, mode):
    explanations = {r[0] for r in sql("SELECT explanation FROM question_versions")}
    assert explanations and all(explanations)
    s = begin(ada, bank, mode=mode)
    seen = [json.dumps(s), ada.get(f"{P}/sessions/{s['id']}").text, ada.get(f"{P}/sessions").text]
    seen += [json.dumps(look(ada, s, n)) for n in range(1, s["total"] + 1)]
    for body in seen:
        assert not any(e in body for e in explanations) and "correct_option" not in body and "option_order" not in body
        assert "fingerprint" not in body and "published_" not in body


def test_question_pages_are_never_cached(client, ada, bank):
    s = begin(ada, bank)
    r = ada.get(f"{P}/sessions/{s['id']}/questions/1")
    assert "no-store" in r.headers["cache-control"]


@pytest.mark.parametrize("extra", [{"score": 5}, {"is_correct": True}, {"correct_option": "A"}, {"user_id": str(uuid.uuid4())}])
def test_scores_cannot_be_sent(ada, bank, extra):
    s = begin(ada, bank)
    assert ada.put(f"{P}/sessions/{s['id']}/questions/1/answer", {"option": "A", **extra}).status_code == 422


@pytest.mark.parametrize("body", [
    {"size": 100000}, {"size": 0}, {"size": -1}, {"mode": "ANSWERS"}, {"difficulty": "' OR 1=1 --"},
    {"topic_ids": ["not-an-id"]}, {"deadline_at": "2030-01-01T00:00:00Z"}, {"status": "COMPLETED"},
])
def test_bad_session_requests_are_refused(ada, bank, body):
    r = ada.post(f"{P}/sessions", {"examination_id": bank["examination_id"], "subject_id": bank["subject_id"], **body})
    if body == {"size": 100000}:  # harmless if accepted: never more than one full set
        assert r.status_code == 422 or r.json()["total"] <= 5
    else:
        assert r.status_code == 422, r.text


@pytest.mark.parametrize("option", ["E", "Z", "", "AB", None, 1, ["A"], {"$ne": "A"}])
def test_bad_answers_are_refused(ada, bank, option):
    s = begin(ada, bank)
    r = ada.put(f"{P}/sessions/{s['id']}/questions/1/answer", {"option": option})
    assert r.status_code in (409, 422) and "result" not in r.json()


@pytest.mark.parametrize("position", ["0", "-1", "6", "999", "abc", "1%27"])
def test_bad_positions_are_refused(ada, bank, position):
    s = begin(ada, bank)
    assert ada.get(f"{P}/sessions/{s['id']}/questions/{position}").status_code in (404, 422)


def test_a_cookie_answer_needs_the_csrf_token(client, ada, bank):
    s = begin(ada, bank)
    cookie = {"Cookie": f"{settings.SESSION_COOKIE_NAME}={ada.token}"}
    path = f"{P}/sessions/{s['id']}/questions/1"
    assert call(client, "GET", path, headers=cookie).status_code == 200
    r = call(client, "PUT", f"{path}/answer", {"option": "A"}, cookie)
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"


def test_fast_copying_is_slowed_per_account_not_per_address(client, owner, ada, bank, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr("app.core.rate_limit.time.time", lambda: 1_900_000_000.0)  # all in one window
    s = begin(ada, bank)
    codes = [ada.get(f"{P}/sessions/{s['id']}/questions/1").status_code for _ in range(125)]
    assert codes[:120] == [200] * 120 and set(codes[120:]) == {429}
    assert subscriber(client, owner, make_plan(owner)).get(f"{P}/sessions").status_code == 200


def test_the_shared_subject_list_holds_nothing_personal(client, owner, ada, bank):
    mine = {e["body"]: e["has_access"] for e in ada.get(f"{P}/examinations").json()}
    theirs = {e["body"]: e["has_access"] for e in make_customer(client).get(f"{P}/examinations").json()}
    assert any(mine.values()) and not any(theirs.values())


def test_practice_works_without_redis(ada, bank, monkeypatch):
    class Down:
        def __getattr__(self, name):
            raise ConnectionError("down")

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    set_redis(Down())
    assert ada.get(f"{P}/examinations").status_code == 200
    s = begin(ada, bank)
    assert ada.put(f"{P}/sessions/{s['id']}/questions/1/answer", {"option": "A"}).json()["result"]


def test_an_overloaded_database_says_try_again(client, ada, monkeypatch):
    from sqlalchemy.exc import TimeoutError as PoolTimeout

    async def full(*_a, **_k):
        raise PoolTimeout("QueuePool limit of size 10 overflow 10 reached")

    monkeypatch.setattr("app.core.dependencies.resolve_session", full)
    r = ada.get(f"{P}/examinations")
    assert r.status_code == 503 and r.headers["retry-after"] == "5" and "QueuePool" not in r.text
