"""Phase 1 question bank: exam setup, papers, sources and licences, versions, answer checks and publication."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.time import utcnow
from app.modules.academic.exam_setup import EXAMS, SUBJECTS, seed_examinations
from app.modules.academic.models import Examination, Subject, Topic
from app.modules.audit.models import AuditEvent
from app.modules.question_bank.models import Question, QuestionSource, QuestionValidation, QuestionVersion
from app.modules.question_bank.schemas import VersionIn
from app.modules.question_bank.service import fingerprint
from tests.db import SessionLocal, sync_engine
from tests.helpers import API, make_customer, make_staff

QB = "/admin/question-bank"
CONTENT = {
    "stem": "What is 7 x 8?",
    "option_a": "54",
    "option_b": "56",
    "option_c": "63",
    "option_d": "48",
    "correct_option": "B",
    "explanation": "7 groups of 8 make 56.",
    "difficulty": "EASY",
}
OPEN = {
    "title": "Test open workbook",
    "rights_holder": "Test author",
    "licence": "CC-BY-4.0",
    "source_url": "https://example.org/workbook",
    "attribution": "Test author, CC BY 4.0",
}
ORIGINAL = {"title": "PrepZentra originals", "rights_holder": "PrepZentra", "licence": "PREPZENTRA-ORIGINAL"}


@pytest.fixture
def exam():
    """JAMB Mathematics with one topic, as the seed command creates it."""
    with sync_engine.begin() as conn:
        seed_examinations(conn)
    with SessionLocal() as db:
        subject_id = db.scalar(select(Subject.id).where(Subject.code == "MATHEMATICS"))
        exam_id = db.scalar(select(Examination.id).where(Examination.code == "UTME"))
        topic = Topic(subject_id=subject_id, code="ARITHMETIC", name="Arithmetic")
        db.add(topic)
        db.commit()
        return {"examination_id": str(exam_id), "subject_id": str(subject_id), "topic_id": str(topic.id)}


@pytest.fixture
def staff(client):
    return {"author": make_staff(client, ["publisher"]), "reviewer": make_staff(client, ["publisher"])}


def add_source(staff, data, *, approve=True):
    source = staff["author"].post(f"{QB}/sources", data)
    assert source.status_code == 201, source.text
    if approve:
        r = staff["reviewer"].post(f"{QB}/sources/{source.json()['id']}/approve")
        assert r.status_code == 200, r.text
    return source.json()["id"]


def add_question(user, exam, source_id, content=None, **extra):
    body = {**exam, "source_id": source_id, "origin": "PRACTICE", "content": {**CONTENT, **(content or {})}, **extra}
    return user.post(f"{QB}/questions", body)


def check(user, question_id, version=1, **extra):
    body = {"version": version, "chosen_option": "B", "single_answer": True, "explanation_correct": True, **extra}
    return user.post(f"{QB}/questions/{question_id}/validations", body)


def publish(user, question_id, version=1):
    return user.post(f"{QB}/questions/{question_id}/publish", {"version": version})


def code(response):
    return response.json()["error"]["code"]


# --------------------------------------------------------------------------- 1.3 exam setup
def test_exam_setup_lists_each_exam_and_never_overwrites_staff_changes(client, exam):
    exams = {e["code"]: e["id"] for e in client.get(f"{API}/academic/examinations").json()["items"]}
    assert set(exams) == {"UTME", "WASSCE", "SSCE"}
    names = {}
    for code_, exam_id in exams.items():
        page = client.get(f"{API}/academic/subjects", params={"examination_id": exam_id, "page_size": 100}).json()
        names[code_] = {s["code"]: s["name"] for s in page["items"]}
    assert {k: len(v) for k, v in names.items()} == {"UTME": 25, "WASSCE": 36, "SSCE": 36}
    assert names["UTME"]["ENGLISH"] == "Use of English" and names["WASSCE"]["ENGLISH"] == "English Language"
    with SessionLocal() as db:
        db.execute(update(Subject).where(Subject.code == "MUSIC").values(status="ARCHIVED", name="Music (paused)"))
        db.commit()
        before = db.scalar(select(func.count()).select_from(Subject))
    with sync_engine.begin() as conn:
        seed_examinations(conn)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Subject)) == before == len(SUBJECTS)
        music = db.scalar(select(Subject).where(Subject.code == "MUSIC"))
        assert (music.status, music.name) == ("ARCHIVED", "Music (paused)")


def test_exam_setup_data_is_consistent():
    for *_, codes, names in EXAMS:
        assert len(set(codes)) == len(codes) and set(codes) <= set(SUBJECTS) and set(names) <= set(codes)
    assert {c for *_, codes, _ in EXAMS for c in codes} == set(SUBJECTS)


# --------------------------------------------------------------------------- 1.4 papers
def test_papers(client, exam, staff):
    author = staff["author"]
    ids = {k: exam[k] for k in ("examination_id", "subject_id")}
    paper = author.post(f"{QB}/papers", {**ids, "year": 2020})
    assert paper.status_code == 201 and paper.json()["sitting"] == "MAIN"
    assert code(author.post(f"{QB}/papers", {**ids, "year": 2020})) == "PAPER_EXISTS"
    assert author.post(f"{QB}/papers", {**ids, "year": 2020, "sitting": "SESSION-2"}).status_code == 201
    assert code(author.post(f"{QB}/papers", {**ids, "year": utcnow().year + 1})) == "PAPER_YEAR_INVALID"
    with SessionLocal() as db:
        solar = str(db.scalar(select(Subject.id).where(Subject.code == "SOLAR-PV")))
    r = author.post(f"{QB}/papers", {**ids, "subject_id": solar, "year": 2020})
    assert code(r) == "EXAM_SUBJECT_INACTIVE"  # JAMB does not examine it
    assert author.get(f"{QB}/papers", params={"year": 2020}).json()["total"] == 2


# --------------------------------------------------------------------------- 1.6 sources
@pytest.mark.parametrize("change", [
    {"licence": "CC-BY-NC-4.0"},  # non-commercial: unusable by a paid service
    {"licence": "CC-BY-ND-4.0"},
    {"attribution": None},
    {"source_url": None},
    {"source_url": "javascript:alert(1)"},
    {"licence": "WRITTEN-PERMISSION"},  # nothing on file
])
def test_unusable_sources_are_refused(client, change):
    author = make_staff(client, ["editor"])
    assert author.post(f"{QB}/sources", {**OPEN, **change}).status_code == 422


def test_source_review_needs_a_second_person_except_the_owner(client, staff):
    source_id = add_source(staff, OPEN, approve=False)
    assert staff["author"].post(f"{QB}/sources/{source_id}/approve").status_code == 403
    r = staff["reviewer"].post(f"{QB}/sources/{source_id}/approve")
    assert r.status_code == 200 and r.json()["owner_approved"] is False
    owner = make_staff(client, ["super_admin"])
    own = owner.post(f"{QB}/sources", ORIGINAL).json()["id"]
    r = owner.post(f"{QB}/sources/{own}/approve")
    assert r.status_code == 200 and r.json()["owner_approved"] is True


def test_withdrawing_a_source_takes_its_questions_down(client, exam, staff):
    source_id = add_source(staff, OPEN)
    question = add_question(staff["author"], exam, source_id).json()["id"]
    assert check(staff["reviewer"], question).status_code == 201
    assert publish(staff["reviewer"], question).status_code == 200
    r = staff["reviewer"].post(f"{QB}/sources/{source_id}/withdraw", {"reason": "licence changed"})
    assert r.status_code == 200 and r.json()["status"] == "WITHDRAWN"
    assert staff["author"].get(f"{QB}/questions/{question}").json()["status"] == "WITHDRAWN"
    assert code(publish(staff["reviewer"], question)) == "SOURCE_NOT_APPROVED"
    assert code(add_question(staff["author"], exam, source_id)) == "SOURCE_NOT_APPROVED"
    with SessionLocal() as db:
        event = db.scalar(select(AuditEvent).where(AuditEvent.action == "question_bank.source.withdrawn"))
        assert event.details == {"reason": "licence changed", "questions_withdrawn": 1}


# --------------------------------------------------------------------------- 1.5 questions and publication
def test_publication_needs_an_approved_source_and_a_passed_independent_check(client, exam, staff):
    author, reviewer = staff["author"], staff["reviewer"]
    source_id = add_source(staff, ORIGINAL, approve=False)
    question = add_question(author, exam, source_id).json()
    qid = question["id"]
    assert question["status"] == "DRAFT" and question["created_with"] == "HUMAN"
    assert code(publish(reviewer, qid)) == "SOURCE_NOT_APPROVED"
    assert reviewer.post(f"{QB}/sources/{source_id}/approve").status_code == 200
    assert code(publish(reviewer, qid)) == "VALIDATION_REQUIRED"
    assert check(author, qid).status_code == 403  # authors cannot check their own answer
    for bad in ({"chosen_option": "A"}, {"single_answer": False}, {"explanation_correct": False}):
        assert check(reviewer, qid, **bad).json()["passed"] is False
        assert code(publish(reviewer, qid)) == "VALIDATION_REQUIRED"
    assert reviewer.post(f"{QB}/questions/{qid}/validations", {
        "version": 1, "chosen_option": "B", "single_answer": True, "explanation_correct": True, "passed": True,
    }).status_code == 422  # the verdict is worked out here, not sent
    assert check(reviewer, qid).json()["passed"] is True
    published = publish(reviewer, qid)
    assert published.status_code == 200 and published.json()["status"] == "PUBLISHED"
    assert code(publish(reviewer, qid)) == "ALREADY_PUBLISHED"


def test_a_later_failed_check_blocks_publication(client, exam, staff):
    qid = add_question(staff["author"], exam, add_source(staff, ORIGINAL)).json()["id"]
    assert check(staff["reviewer"], qid).json()["passed"] is True
    assert check(staff["reviewer"], qid, chosen_option="C").json()["passed"] is False
    assert code(publish(staff["reviewer"], qid)) == "VALIDATION_REQUIRED"


def test_a_new_version_must_be_checked_while_the_old_one_stays_published(client, exam, staff):
    author, reviewer = staff["author"], staff["reviewer"]
    qid = add_question(author, exam, add_source(staff, ORIGINAL)).json()["id"]
    check(reviewer, qid)
    live = publish(reviewer, qid).json()["published_version_id"]
    new = author.post(f"{QB}/questions/{qid}/versions", {**CONTENT, "explanation": "8 + 8 + ... seven times is 56."})
    assert new.status_code == 201 and new.json()["number"] == 2
    assert code(check(reviewer, qid, version=1)) == "QUESTION_VERSION_STALE"
    assert code(publish(reviewer, qid, version=1)) == "QUESTION_VERSION_STALE"
    assert code(publish(reviewer, qid, version=2)) == "VALIDATION_REQUIRED"
    detail = author.get(f"{QB}/questions/{qid}").json()
    assert detail["status"] == "PUBLISHED" and detail["published_version_id"] == live
    assert [v["number"] for v in detail["versions"]] == [2, 1] and len(detail["validations"]) == 1
    check(reviewer, qid, version=2)
    assert publish(reviewer, qid, version=2).json()["published_version_id"] == new.json()["id"]


def test_owner_works_alone_but_still_has_to_answer_the_question(client, exam):
    owner = make_staff(client, ["super_admin"])
    source_id = owner.post(f"{QB}/sources", ORIGINAL).json()["id"]
    owner.post(f"{QB}/sources/{source_id}/approve")
    qid = add_question(owner, exam, source_id).json()["id"]
    assert code(publish(owner, qid)) == "VALIDATION_REQUIRED"
    assert check(owner, qid, chosen_option="D").json()["passed"] is False
    r = check(owner, qid)
    assert r.json()["passed"] is True and r.json()["owner_validated"] is True
    assert publish(owner, qid).status_code == 200


def test_past_questions_need_a_real_paper_and_licensed_source(client, exam, staff):
    author = staff["author"]
    paper = author.post(f"{QB}/papers", {k: exam[k] for k in ("examination_id", "subject_id")} | {"year": 2019}).json()
    original, licensed = add_source(staff, ORIGINAL), add_source(staff, OPEN)
    past = {"origin": "PAST", "paper_id": paper["id"], "paper_number": 1}
    assert add_question(author, exam, licensed, origin="PAST").status_code == 422
    assert add_question(author, exam, licensed, paper_id=paper["id"], paper_number=1).status_code == 422
    assert code(add_question(author, exam, original, **past)) == "PAST_SOURCE_INVALID"
    r = add_question(author, exam, licensed, {"option_e": "none of these"}, **past)
    assert r.status_code == 201, r.text  # real papers may have five options
    assert code(add_question(author, exam, licensed, **past)) == "PAPER_NUMBER_TAKEN"
    assert add_question(author, exam, licensed, {"option_e": "none of these"}).status_code == 422
    paper_path = f"{QB}/papers/{paper['id']}"
    assert staff["reviewer"].patch(paper_path, {"status": "ARCHIVED"}).status_code == 200
    assert code(add_question(author, exam, licensed, **{**past, "paper_number": 2})) == "PAPER_INVALID"


def test_the_same_practice_question_is_published_once(client, exam, staff):
    source_id = add_source(staff, ORIGINAL)
    first = add_question(staff["author"], exam, source_id).json()["id"]
    reordered = {"stem": "  what is 7 x 8? ", "option_a": "56", "option_b": "54", "correct_option": "A"}
    second = add_question(staff["author"], exam, source_id, reordered).json()["id"]
    check(staff["reviewer"], first)
    check(staff["reviewer"], second, chosen_option="A")
    assert publish(staff["reviewer"], first).status_code == 200
    assert code(publish(staff["reviewer"], second)) == "DUPLICATE_QUESTION"
    r = staff["reviewer"].post(f"{QB}/questions/{first}/withdraw", {"reason": "replaced"})
    assert r.status_code == 200 and r.json()["published_version_id"] is None
    assert publish(staff["reviewer"], second).status_code == 200


def test_fingerprint_keeps_answers_that_differ_only_in_capitals():
    pea = {**CONTENT, "option_a": "TT", "option_b": "Tt", "option_c": "tt", "option_d": "T"}
    other = {**pea, "option_d": "t"}
    assert fingerprint(VersionIn(**pea)) != fingerprint(VersionIn(**other))


@pytest.mark.parametrize("change", [
    {"option_b": "54"}, {"option_c": " "}, {"correct_option": "E"}, {"explanation": ""}, {"stem": ""},
])
def test_malformed_questions_are_refused(client, exam, staff, change):
    assert add_question(staff["author"], exam, str(uuid.uuid4()), change).status_code == 422


def test_topic_must_belong_to_the_subject(client, exam, staff):
    with SessionLocal() as db:
        physics = db.scalar(select(Subject.id).where(Subject.code == "PHYSICS"))
        topic = Topic(subject_id=physics, code="WAVES", name="Waves")
        db.add(topic)
        db.commit()
        other = str(topic.id)
    r = add_question(staff["author"], {**exam, "topic_id": other}, add_source(staff, ORIGINAL))
    assert code(r) == "TOPIC_INACTIVE"


# --------------------------------------------------------------------------- access and database rules
def test_question_bank_access(client, exam):
    customer, editor = make_customer(client), make_staff(client, ["editor"])
    finance, admin = make_staff(client, ["finance_officer"]), make_staff(client, ["administrator"])
    for path in ("papers", "sources", "questions", f"questions/{uuid.uuid4()}"):
        assert client.get(f"{API}{QB}/{path}").status_code == 401
        for user in (customer, finance, admin):  # answers are visible here
            assert user.get(f"{QB}/{path}").status_code == 403
    source_id = editor.post(f"{QB}/sources", ORIGINAL).json()["id"]
    question = add_question(editor, exam, source_id)
    assert question.status_code == 201
    qid = question.json()["id"]
    assert editor.post(f"{QB}/sources/{source_id}/approve").status_code == 403
    assert check(editor, qid).status_code == 403 and publish(editor, qid).status_code == 403


def test_database_blocks_unchecked_publication_and_history_edits(client, exam, staff):
    qid = uuid.UUID(add_question(staff["author"], exam, add_source(staff, ORIGINAL)).json()["id"])
    check(staff["reviewer"], qid, chosen_option="A")  # a failed check
    with SessionLocal() as db:
        version = db.scalar(select(QuestionVersion))
        failed = db.scalar(select(QuestionValidation))
        base = {"status": "PUBLISHED", "published_fingerprint": version.fingerprint}
        attempts = (
            base,
            {**base, "published_version_id": version.id},
            {**base, "published_version_id": version.id, "published_validation_id": failed.id, "published_passed": True},
            {**base, "published_version_id": version.id, "published_validation_id": failed.id, "published_passed": False},
            {"origin": "PAST"},
        )
        for values in attempts:
            with pytest.raises(IntegrityError):
                db.execute(update(Question).where(Question.id == qid).values(**values))
            db.rollback()
        for statement in ("UPDATE question_versions SET correct_option = 'A'", "DELETE FROM question_versions",
                          "UPDATE question_validations SET passed = true", "DELETE FROM question_validations"):
            with pytest.raises(DBAPIError, match="append-only"):
                db.execute(text(statement))
            db.rollback()


def test_expired_permission_blocks_publication(client, exam, staff):
    permission = {"title": "Test permission", "rights_holder": "Test holder", "licence": "WRITTEN-PERMISSION",
                  "evidence_reference": "file-1", "valid_until": (utcnow() + timedelta(days=1)).isoformat()}
    source_id = add_source(staff, permission)
    qid = add_question(staff["author"], exam, source_id).json()["id"]
    check(staff["reviewer"], qid)
    with SessionLocal() as db:
        db.execute(update(QuestionSource).values(valid_until=utcnow() - timedelta(seconds=1)))
        db.commit()
    assert code(publish(staff["reviewer"], qid)) == "SOURCE_NOT_APPROVED"
