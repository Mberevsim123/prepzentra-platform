"""Phase 4: practice sessions, marking, mocks, revision, bookmarks, progress and reports."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from app.core.config import settings
from tests.db import run_db
from tests.helpers import make_customer, make_staff
from tests.practice import (
    P,
    begin,
    build_bank,
    code,
    letter,
    look,
    question_ids,
    respond,
    session_size,
    subscriber,
)
from tests.question_ai import sql
from tests.subscriptions import make_plan, shift, subscriptions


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


# ------------------------------------------------------------------------------------- access
def test_practice_needs_a_subscription(client, owner, bank):
    visitor = make_customer(client)
    assert code(begin(visitor, bank, expect=403)) == "SUBSCRIPTION_REQUIRED"
    exams = visitor.get(f"{P}/examinations").json()
    assert {e["body"] for e in exams} == {"JAMB", "WAEC", "NECO"} and not any(e["has_access"] for e in exams)
    maths = next(s for e in exams if e["body"] == "JAMB" for s in e["subjects"] if s["name"] == "Mathematics")
    assert (maths["available"], maths["session_size"], maths["ready"]) == (15, 5, True)


def test_a_plan_for_another_exam_is_not_enough(client, owner, bank):
    waec = sql("SELECT id FROM academic_examinations WHERE code = 'WASSCE'")[0][0]
    assert code(begin(subscriber(client, owner, make_plan(owner, exams=[str(waec)])), bank, expect=403)) == "SUBSCRIPTION_REQUIRED"


def test_access_ends_with_the_subscription_but_scores_stay(ada, bank):
    s = begin(ada, bank)
    respond(ada, s, 1)
    shift(subscriptions(ada)[0]["id"], timedelta(days=-31))
    assert code(look(ada, s, 1, expect=403)) == "SUBSCRIPTION_REQUIRED"
    r = ada.put(f"{P}/sessions/{s['id']}/questions/2/answer", {"option": "A"})
    assert r.status_code == 403
    assert ada.post(f"{P}/sessions/{s['id']}/finish").json()["score"] == 1
    assert ada.get(f"{P}/progress/{bank['examination_id']}").json()["subjects"][0]["correct"] == 1


def test_sessions_are_private(client, owner, ada, bank):
    s, other = begin(ada, bank), subscriber(client, owner)
    assert other.get(f"{P}/sessions/{s['id']}").status_code == 404
    look(other, s, 1, expect=404)
    assert other.put(f"{P}/sessions/{s['id']}/questions/1/answer", {"option": "A"}).status_code == 404
    assert other.post(f"{P}/sessions/{s['id']}/finish").status_code == 404


# ------------------------------------------------------------------------------------- learning mode
def test_the_whole_set_is_chosen_at_the_start_and_answers_are_hidden(ada, bank):
    s = begin(ada, bank)
    assert s["total"] == 5 and [i["position"] for i in s["items"]] == [1, 2, 3, 4, 5]
    assert "SECRET" not in json.dumps(s)
    seen = set()
    for n in range(1, 6):
        q = look(ada, s, n)
        text = json.dumps(q)
        assert q["result"] is None and "SECRET" not in text and "correct_option" not in text
        assert len(q["options"]) in (4, 5)
        seen.add(q["question_id"])
    assert len(seen) == 5
    look(ada, s, 6, expect=404)


def test_learning_marks_at_once_and_finishes_itself(ada, bank):
    s = begin(ada, bank)
    first = respond(ada, s, 1)
    assert first["result"]["correct"] is True and first["result"]["explanation"].startswith("SECRET")
    second = respond(ada, s, 2, right=False)
    assert second["result"]["correct"] is False
    again = look(ada, s, 2)
    assert again["result"]["correct_option"] == letter(again) and again["chosen_option"] == second["chosen_option"]
    assert look(ada, s, 3)["result"] is None  # answering one never reveals another
    for n in (3, 4):
        assert respond(ada, s, n)["session_completed"] is False
    assert respond(ada, s, 5)["session_completed"] is True
    done = ada.get(f"{P}/sessions/{s['id']}").json()
    assert (done["status"], done["score"], done["answered"], done["marked_out_of"]) == ("COMPLETED", 4, 5, 5)
    assert [i["state"] for i in done["items"]] == ["CORRECT", "INCORRECT", "CORRECT", "CORRECT", "CORRECT"]


def test_an_answer_cannot_be_changed_and_a_retry_is_harmless(ada, bank):
    s = begin(ada, bank)
    wrong = respond(ada, s, 1, right=False)
    url = f"{P}/sessions/{s['id']}/questions/1/answer"
    assert ada.put(url, {"option": wrong["chosen_option"]}).json()["result"] == wrong["result"]
    r = ada.put(url, {"option": wrong["result"]["correct_option"]})
    assert r.status_code == 409 and code(r.json()) == "ALREADY_ANSWERED"
    assert ada.put(url, {"option": "A", "is_correct": True}).status_code == 422
    q = look(ada, s, 2)
    if len(q["options"]) == 4:
        assert ada.put(f"{P}/sessions/{s['id']}/questions/2/answer", {"option": "E"}).status_code == 409


def test_resume_instead_of_a_second_session(ada, bank):
    s = begin(ada, bank)
    respond(ada, s, 1)
    clash = begin(ada, bank, expect=409)
    assert code(clash) == "SESSION_IN_PROGRESS" and clash["error"]["details"]["session_id"] == s["id"]
    assert ada.get(f"{P}/sessions?status=ACTIVE").json()["items"][0]["id"] == s["id"]
    assert ada.get(f"{P}/sessions/{s['id']}").json()["items"][0]["state"] == "CORRECT"
    ada.post(f"{P}/sessions/{s['id']}/finish")
    assert begin(ada, bank)["id"] != s["id"]


def test_finishing_early_counts_the_rest_as_missed(ada, bank):
    s = begin(ada, bank)
    respond(ada, s, 1)
    done = ada.post(f"{P}/sessions/{s['id']}/finish").json()
    assert (done["score"], done["answered"], done["marked_out_of"]) == (1, 1, 5)
    r = ada.put(f"{P}/sessions/{s['id']}/questions/2/answer", {"option": "A"})
    assert r.status_code == 409 and code(r.json()) == "SESSION_FINISHED"
    assert ada.post(f"{P}/sessions/{s['id']}/finish").json()["score"] == 1


def test_options_are_shuffled(ada, bank):
    letters = set()
    for _ in range(3):
        s = begin(ada, bank, choose_from="ALL")
        letters |= {letter(look(ada, s, n)) for n in range(1, 6)}
        ada.post(f"{P}/sessions/{s['id']}/finish")
    assert len(letters) > 1


# ------------------------------------------------------------------------------------- selection
def test_unseen_questions_come_first_and_topics_are_balanced(ada, bank):
    seen: list[str] = []
    for _ in range(3):
        s = begin(ada, bank)
        ids = [look(ada, s, n) for n in range(1, 6)]
        assert max(sum(q["topic"] == t for q in ids) for t in {q["topic"] for q in ids}) <= 4
        seen += [q["question_id"] for q in ids]
        ada.post(f"{P}/sessions/{s['id']}/finish")
    assert len(set(seen)) == 15  # three sessions, no repeats
    assert begin(ada, bank)["total"] == 5  # then questions come round again


def test_filters(ada, bank):
    s = begin(ada, bank, topic_ids=[bank["topics"]["Algebra"]], difficulty="EASY")
    assert s["total"] == 2
    assert all(look(ada, s, n)["topic"] == "Algebra" and look(ada, s, n)["difficulty"] == "EASY" for n in (1, 2))
    ada.post(f"{P}/sessions/{s['id']}/finish")
    s = begin(ada, bank, size=100)
    assert s["total"] == 5  # never more than one full session
    ada.post(f"{P}/sessions/{s['id']}/finish")
    waec = sql("SELECT examination_id, subject_id FROM academic_examination_subjects es JOIN academic_examinations e "
               "ON e.id = es.examination_id WHERE e.code = 'WASSCE' LIMIT 1")[0]
    empty = {"examination_id": str(waec[0]), "subject_id": str(waec[1])}
    assert code(begin(ada, empty, expect=409)) == "NO_QUESTIONS"
    begin(ada, bank, expect=422, mode="MOCK", difficulty="EASY")


def test_choices_list_topics_and_past_papers(ada, bank):
    body = ada.get(f"{P}/examinations/{bank['examination_id']}/subjects/{bank['subject_id']}").json()
    assert {t["name"]: t["available"] for t in body["topics"]} == {"Algebra": 6, "Geometry": 6, "Paper topic": 3}
    assert [(p["year"], p["available"]) for p in body["papers"]] == [(2020, 3)]


def test_past_paper_keeps_its_order_year_and_credit(ada, bank):
    s = begin(ada, bank, paper_id=bank["paper_id"])
    assert s["total"] == 3
    for n in range(1, 4):
        q = look(ada, s, n)
        assert q["stem"] == f"Paper topic question {n - 1}" and letter(q) == "B"
        assert (q["kind"], q["paper_year"], q["written_with_ai"]) == ("PAST", 2020, False)
        assert q["attribution"] == "Example, CC BY 4.0"
    assert len(look(ada, s, 1)["options"]) == 5


def test_revision_of_wrong_answers(ada, bank):
    assert code(begin(ada, bank, expect=409, choose_from="INCORRECT")) == "NO_QUESTIONS"
    s = begin(ada, bank)
    missed = {look(ada, s, n)["question_id"] for n in (1, 2)}
    for n in range(1, 6):
        respond(ada, s, n, right=n > 2)
    again = begin(ada, bank, choose_from="INCORRECT")
    assert {look(ada, again, n)["question_id"] for n in range(1, again["total"] + 1)} == missed
    for n in (1, 2):
        respond(ada, again, n)
    assert code(begin(ada, bank, expect=409, choose_from="INCORRECT")) == "NO_QUESTIONS"  # now right, so it leaves


# ------------------------------------------------------------------------------------- mock examinations
def test_mock_gives_nothing_away_until_it_ends(ada, bank):
    s = begin(ada, bank, mode="MOCK")
    a = respond(ada, s, 1, right=False)
    assert a["result"] is None and look(ada, s, 1)["result"] is None
    assert ada.get(f"{P}/sessions/{s['id']}").json()["items"][0]["state"] == "ANSWERED"
    assert ada.get(f"{P}/progress/{bank['examination_id']}").json()["subjects"] == []
    assert respond(ada, s, 1)["result"] is None  # changed before the end
    assert respond(ada, s, 2)["session_completed"] is False
    done = ada.post(f"{P}/sessions/{s['id']}/finish").json()
    assert (done["score"], done["answered"], done["marked_out_of"]) == (2, 2, 5)
    assert look(ada, s, 3)["result"]["explanation"].startswith("SECRET")
    assert ada.get(f"{P}/progress/{bank['examination_id']}").json()["subjects"][0]["answered"] == 2


def test_mock_closes_when_time_is_up(ada, bank):
    s = begin(ada, bank, mode="MOCK")
    respond(ada, s, 1)
    choice = letter(look(ada, s, 2))
    sql("UPDATE practice_sessions SET deadline_at = now() - interval '1 second'")
    r = ada.put(f"{P}/sessions/{s['id']}/questions/2/answer", {"option": choice})
    assert r.status_code == 409 and code(r.json()) == "SESSION_FINISHED"
    done = ada.get(f"{P}/sessions/{s['id']}").json()
    assert (done["status"], done["score"], done["answered"]) == ("COMPLETED", 1, 1)
    assert done["finished_at"] == done["deadline_at"]


def test_an_abandoned_mock_does_not_block_or_hide(ada, bank):
    begin(ada, bank, mode="MOCK")
    sql("UPDATE practice_sessions SET deadline_at = now() - interval '1 hour'")
    begin(ada, bank)
    assert ada.get(f"{P}/sessions").json()["total"] == 2


def test_mock_needs_a_full_set(ada, bank):
    session_size(20)
    assert code(begin(ada, bank, expect=409, mode="MOCK")) == "NOT_ENOUGH_QUESTIONS"
    assert begin(ada, bank)["total"] == 15


# ------------------------------------------------------------------------------------- withdrawn questions
def test_a_withdrawn_question_is_skipped_and_not_marked(ada, bank, owner):
    s = begin(ada, bank)
    gone = look(ada, s, 3)["question_id"]
    respond(ada, s, 1)
    assert owner.post(f"/admin/question-bank/questions/{gone}/withdraw", {"reason": "Wrong answer"}).status_code == 200
    assert code(look(ada, s, 3, expect=409)) == "QUESTION_REMOVED"
    for n in (2, 4, 5):
        last = respond(ada, s, n)
    assert last["session_completed"] is True
    done = ada.get(f"{P}/sessions/{s['id']}").json()
    assert (done["score"], done["marked_out_of"]) == (4, 4) and done["items"][2]["state"] == "REMOVED"


def test_losing_the_licence_hides_answered_questions_but_keeps_the_score(ada, bank, owner):
    s = begin(ada, bank)
    respond(ada, s, 1)
    sql("UPDATE question_sources SET valid_until = now() - interval '1 minute'")
    look(ada, s, 1, expect=409)
    assert ada.post(f"{P}/sessions/{s['id']}/finish").json()["score"] == 1
    assert code(begin(ada, bank, expect=409)) == "NO_QUESTIONS"


def test_a_corrected_question_does_not_change_a_running_session(ada, bank):
    s = begin(ada, bank)
    before = look(ada, s, 1)
    sql("INSERT INTO question_versions (id, question_id, number, stem, option_a, option_b, option_c, option_d, correct_option, "
        "explanation, difficulty, fingerprint, created_by, created_at) SELECT gen_random_uuid(), question_id, 2, 'NEW', "
        "option_a, option_b, option_c, option_d, 'A', explanation, difficulty, 'x', created_by, now() "
        "FROM question_versions WHERE question_id = :q", q=before["question_id"])
    assert look(ada, s, 1)["stem"] == before["stem"] and respond(ada, s, 1)["result"]["correct"] is True


# ------------------------------------------------------------------------------------- limits
def test_daily_limit(ada, bank, monkeypatch):
    monkeypatch.setattr(settings, "PRACTICE_DAILY_QUESTIONS", 9)
    s = begin(ada, bank)
    ada.post(f"{P}/sessions/{s['id']}/finish")
    assert code(begin(ada, bank, expect=429)) == "DAILY_PRACTICE_LIMIT"


# ------------------------------------------------------------------------------------- bookmarks, progress, reports
def test_bookmarks(ada, bank, client, owner):
    s = begin(ada, bank)
    q = look(ada, s, 1)["question_id"]
    for _ in range(2):
        assert ada.put(f"{P}/bookmarks/{q}").status_code == 204
    assert look(ada, s, 1)["bookmarked"] is True
    listed = ada.get(f"{P}/bookmarks?examination_id={bank['examination_id']}&subject_id={bank['subject_id']}").json()
    assert listed["total"] == 1 and listed["items"][0]["question_id"] == q and "SECRET" not in json.dumps(listed)
    ada.post(f"{P}/sessions/{s['id']}/finish")
    marked = begin(ada, bank, choose_from="BOOKMARKED")
    assert marked["total"] == 1 and look(ada, marked, 1)["question_id"] == q
    assert ada.delete(f"{P}/bookmarks/{q}").status_code == 204
    unseen = next(i for i in question_ids() if i not in {look(ada, marked, 1)["question_id"]})
    assert subscriber(client, owner).put(f"{P}/bookmarks/{unseen}").status_code == 404


def test_progress_by_subject_and_topic(ada, bank):
    s = begin(ada, bank, topic_ids=[bank["topics"]["Algebra"]])
    for n in range(1, 5):
        respond(ada, s, n, right=n != 1)
    subject = ada.get(f"{P}/progress/{bank['examination_id']}").json()["subjects"]
    assert [(r["name"], r["answered"], r["correct"], r["percent"]) for r in subject] == [("Mathematics", 4, 3, 75)]
    topics = ada.get(f"{P}/progress/{bank['examination_id']}/{bank['subject_id']}").json()["topics"]
    assert [(r["name"], r["answered"]) for r in topics] == [("Algebra", 4)]


def test_reports_reach_staff(ada, bank, client, owner):
    s = begin(ada, bank)
    q = look(ada, s, 1)["question_id"]
    url = f"{P}/questions/{q}/reports"
    assert ada.post(url, {"reason": "OTHER"}).status_code == 422
    assert ada.post(url, {"reason": "WRONG_ANSWER", "details": "I get 7."}).status_code == 201
    assert ada.post(url, {"reason": "UNCLEAR"}).status_code == 409
    assert subscriber(client, owner).post(url, {"reason": "UNCLEAR"}).status_code == 404  # never given this question
    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    assert editor.get("/admin/question-reports").status_code == 403
    items = publisher.get("/admin/question-reports").json()["items"]
    assert [(i["reason"], i["details"]) for i in items] == [("WRONG_ANSWER", "I get 7.")] and "user_id" not in items[0]
    done = publisher.post(f"/admin/question-reports/{items[0]['id']}/resolve", {"status": "DISMISSED", "note": "Checked."})
    assert done.json()["status"] == "DISMISSED"
    assert publisher.get("/admin/question-reports").json()["total"] == 0
    assert ada.post(url, {"reason": "UNCLEAR"}).status_code == 201


# ------------------------------------------------------------------------------------- personal data
def test_export_and_erasure(ada, bank, owner):
    from app.modules.operations.service import data_export

    s = begin(ada, bank, mode="MOCK")
    respond(ada, s, 1)
    q = look(ada, s, 1)["question_id"]
    ada.put(f"{P}/bookmarks/{q}")
    ada.post(f"{P}/questions/{q}/reports", {"reason": "OTHER", "details": "My name is Ada"})
    mine = run_db(lambda db: data_export(db, ada.user_id))["exam_practice"]
    assert len(mine["sessions"]) == len(mine["bookmarks"]) == len(mine["question_reports"]) == 1
    assert mine["answers"] == [] and "SECRET" not in json.dumps(mine)  # a running mock is not given away
    owner.step_up()
    from app.modules.practice.service import erase_user

    async def erase(db):
        await erase_user(db, ada.user_id)
        await db.commit()

    run_db(erase)
    for table in ("practice_sessions", "practice_items", "practice_bookmarks"):
        assert sql(f"SELECT count(*) FROM {table}")[0][0] == 0
    assert tuple(sql("SELECT user_id, details, reason FROM question_reports")[0]) == (None, None, "OTHER")


def test_no_ai_is_called(ada, bank):
    from app.integrations.ai.gateway import Gateway, set_gateway
    from app.integrations.ai.memory_provider import MemoryProvider

    ai = MemoryProvider()
    set_gateway(Gateway([ai]))
    s = begin(ada, bank)
    for n in range(1, 6):
        respond(ada, s, n)
    set_gateway(None)
    assert ai.requests == []


def test_mock_time_follows_the_examination(ada, bank, owner):
    from datetime import datetime

    exams = {e["body"]: {s["name"]: s for s in e["subjects"]} for e in ada.get(f"{P}/examinations").json()}
    assert exams["JAMB"]["Mathematics"]["mock_minutes"] == 4  # 5 questions at 40 seconds, rounded up
    assert next(s for n, s in exams["WAEC"].items() if "Mathematics" in n and "Further" not in n)["mock_minutes"] == 5
    s = begin(ada, bank, mode="MOCK")
    allowed = datetime.fromisoformat(s["deadline_at"]) - datetime.fromisoformat(s["created_at"])
    assert 199 < allowed.total_seconds() <= 200
    url = f"/admin/question-generation/subjects/{bank['examination_id']}/{bank['subject_id']}"
    body = {"session_size": 40, "bank_target": 200, "auto_generate": False}
    assert owner.put(url, body).json()["mock_seconds_per_question"] == 40  # unchanged when left out
    assert owner.put(url, {**body, "mock_seconds_per_question": 90}).json()["mock_seconds_per_question"] == 90


def test_the_public_list_shows_subjects_but_no_counts(client, bank):
    r = client.get(f"{settings.API_PREFIX}{P}/catalogue")
    assert r.status_code == 200 and "public" in r.headers["cache-control"]
    exams = {e["body"]: {s["name"]: s for s in e["subjects"]} for e in r.json()}
    assert set(exams) == {"JAMB", "WAEC", "NECO"}
    maths = exams["JAMB"]["Mathematics"]
    assert maths["has_questions"] and maths["ready"] and "available" not in maths
    assert not exams["JAMB"]["Physics"]["has_questions"] and "has_access" not in r.text
