from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from sqlalchemy import event

from app.core.database import SessionLocal as AsyncSessionLocal
from app.core.database import engine
from app.modules.academic import service
from tests.helpers import API, PASSWORD, create_user, make_customer, make_staff
from tests.integration.test_academic_subjects import EXAMS, put_link


def setup_exam(client):
    author = make_staff(client, ["publisher"])
    customer = make_customer(client)
    body = author.post("/admin/academic/examination-bodies", {"code": "EXAMBODY", "name": "Body"}).json()
    exam = author.post(EXAMS, {"body_id": body["id"], "code": "EXAM", "name": "Exam"}).json()
    subjects = []
    for code in ("MATHS", "ENGLISH", "BIOLOGY"):
        result = author.post("/admin/academic/subjects", {"code": code, "name": code.title()})
        assert result.status_code == 201, result.text
        subjects.append(result.json()["id"])
        assert put_link(author, exam["id"], subjects[-1], "ACTIVE").status_code == 200
    return author, customer, body["id"], exam["id"], subjects


def test_selection_checks_status_and_associations(client):
    author, customer, body_id, exam_id, subjects = setup_exam(client)
    path = f"/academic/examinations/{exam_id}/subject-selection-check"
    assert client.post(API + path, json={"subject_ids": subjects}).status_code == 401
    assert make_customer(client, verified=False).post(path, {"subject_ids": subjects}).status_code == 403
    result = customer.post(path, {"subject_ids": subjects})
    assert result.status_code == 200, result.text
    assert result.json() == {"examination_id": exam_id, "subject_ids": subjects}
    for invalid in ([], [subjects[0], subjects[0]], [str(uuid.uuid4())] * 31):
        assert customer.post(path, {"subject_ids": invalid}).status_code == 422
    assert customer.post(path, {"subject_ids": [str(uuid.uuid4())]}).status_code == 409
    assert customer.post(path, {"subject_ids": subjects, "user_id": str(uuid.uuid4())}).status_code == 422
    assert (
        customer.post(
            f"/academic/examinations/{uuid.uuid4()}/subject-selection-check", {"subject_ids": subjects}
        ).status_code
        == 404
    )
    assert put_link(author, exam_id, subjects[0], "ARCHIVED").status_code == 200
    assert customer.post(path, {"subject_ids": subjects}).status_code == 409
    assert put_link(author, exam_id, subjects[0], "ACTIVE").status_code == 200
    assert author.patch(f"/admin/academic/subjects/{subjects[0]}", {"status": "ARCHIVED"}).status_code == 200
    assert customer.post(path, {"subject_ids": subjects}).status_code == 409
    assert author.patch(f"/admin/academic/subjects/{subjects[0]}", {"status": "ACTIVE"}).status_code == 200
    for route, identifier in (("examinations", exam_id), ("examination-bodies", body_id)):
        assert (
            author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ARCHIVED"}).status_code == 200
        )
        assert customer.post(path, {"subject_ids": subjects}).status_code == 409
        assert author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ACTIVE"}).status_code == 200


def test_exam_and_subject_discovery_does_not_require_an_institution(client):
    staff = make_staff(client, ["publisher"])
    customer = make_customer(client)
    country = staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"}).json()
    subjects = {}
    for code in ("MATHEMATICS", "ENGLISH"):
        result = staff.post("/admin/academic/subjects", {"code": code, "name": code.title()})
        assert result.status_code == 201, result.text
        subjects[code] = result.json()["id"]

    exams = []
    for code in ("EXAM-A", "EXAM-B", "EXAM-C"):
        body_result = staff.post("/admin/academic/examination-bodies", {"code": code, "name": code})
        assert body_result.status_code == 201, body_result.text
        body_id = body_result.json()["id"]
        assert (
            staff.client.put(
                API + f"/admin/academic/examination-bodies/{body_id}/countries/{country['id']}",
                headers=staff.headers(),
                json={"status": "ACTIVE"},
            ).status_code
            == 200
        )
        exam_result = staff.post(EXAMS, {"body_id": body_id, "code": code, "name": code})
        assert exam_result.status_code == 201, exam_result.text
        exam_id = exam_result.json()["id"]
        exams.append(exam_id)
        assert put_link(staff, exam_id, subjects["MATHEMATICS"], "ACTIVE").status_code == 200

    assert put_link(staff, exams[0], subjects["ENGLISH"], "ACTIVE").status_code == 200
    available = client.get(API + "/academic/examinations").json()
    assert {item["id"] for item in available["items"]} == set(exams)
    for exam_id in exams:
        listed = client.get(API + "/academic/subjects", params={"examination_id": exam_id}).json()
        expected = {subjects["MATHEMATICS"]}
        if exam_id == exams[0]:
            expected.add(subjects["ENGLISH"])
        assert {item["id"] for item in listed["items"]} == expected
        path = f"/academic/examinations/{exam_id}/subject-selection-check"
        assert customer.post(path, {"subject_ids": [subjects["MATHEMATICS"]]}).status_code == 200
    assert (
        customer.post(
            f"/academic/examinations/{exams[1]}/subject-selection-check",
            {"subject_ids": [subjects["ENGLISH"]]},
        ).status_code
        == 409
    )


def test_query_count_and_shared_lock(client):
    author, customer, _, exam_id, subjects = setup_exam(client)
    path = f"/academic/examinations/{exam_id}/subject-selection-check"

    def count(ids):
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = customer.post(path, {"subject_ids": ids})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200, response.text
        return len(statements)

    assert count(subjects[:1]) == count(subjects)

    async def hold():
        started, finished = Event(), Event()

        def archive():
            started.set()
            try:
                return author.patch(f"/admin/academic/subjects/{subjects[0]}", {"status": "ARCHIVED"})
            finally:
                finished.set()

        async with AsyncSessionLocal() as db:
            await service.academic_service.check_subject_selection(
                db, uuid.UUID(exam_id), [uuid.UUID(item) for item in subjects]
            )
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(archive)
                assert started.wait(5)
                try:
                    assert not finished.wait(0.2)
                finally:
                    await db.rollback()
                assert future.result(timeout=10).status_code == 200

    asyncio.run(hold())
    assert customer.post(path, {"subject_ids": subjects}).status_code == 409


def test_cookie_subject_check_requires_csrf_and_origin(client):
    _, _, _, exam_id, subjects = setup_exam(client)
    create_user("subject-cookie@example.com")
    login = client.post(
        API + "/auth/login", json={"email": "subject-cookie@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]
    path = API + f"/academic/examinations/{exam_id}/subject-selection-check"
    assert client.post(path, json={"subject_ids": subjects}).json()["error"]["code"] == "CSRF_FAILED"
    rejected = client.post(
        path, json={"subject_ids": subjects}, headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"}
    )
    assert rejected.status_code == 403 and rejected.json()["error"]["code"] == "ORIGIN_REJECTED"
    assert (
        client.post(
            path,
            json={"subject_ids": subjects},
            headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
        ).status_code
        == 200
    )
