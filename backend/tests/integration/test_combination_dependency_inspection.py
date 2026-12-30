from __future__ import annotations

import uuid

from sqlalchemy import delete, event

from app.core.database import engine
from app.core.time import utcnow
from app.modules.academic.models import (
    AcademicInstitution,
    AdmissionRequirement,
    Examination,
    ExaminationSubject,
    ProgrammeOffering,
    SubjectCombination,
)
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_subjects import put_link
from tests.integration.test_combination_examinations import LINKS, setup_link
from tests.integration.test_subject_combinations import COMBINATIONS


def test_inspection_tracks_current_dependencies(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    combo, data = setup_link(author, reviewer)
    link = author.post(LINKS, data).json()
    path = f"{LINKS}/{link['id']}/dependencies"
    initial = author.get(path)
    assert initial.status_code == 200, initial.text
    report = initial.json()
    assert report["link_status"] == "DRAFT" and report["subject_count"] == 4
    assert report["inactive_or_unlinked_subject_count"] == 0
    assert report["combination_snapshot_present"] is True
    assert report["unit_status"] == "ACTIVE" and report["body_in_institution_country_status"] is None
    assert reviewer.post(f"{LINKS}/{link['id']}/approve").status_code == 200
    with SessionLocal() as db:
        requirement = db.get(AdmissionRequirement, uuid.UUID(combo["requirement_id"]))
        offering = db.get(ProgrammeOffering, requirement.offering_id)
        institution = db.get(AcademicInstitution, offering.institution_id)
        exam = db.get(Examination, uuid.UUID(data["examination_id"]))
        ids = (
            str(offering.id),
            str(institution.id),
            str(institution.country_id),
            str(offering.unit_id),
            str(offering.programme_id),
            str(exam.body_id),
        )
    offering_id, institution_id, country_id, unit_id, programme_id, body_id = ids
    with SessionLocal() as db:
        offering = db.get(ProgrammeOffering, uuid.UUID(offering_id))
        offering.unit_id = None
        db.commit()
    assert author.get(path).json()["unit_status"] is None
    with SessionLocal() as db:
        offering = db.get(ProgrammeOffering, uuid.UUID(offering_id))
        offering.unit_id = uuid.UUID(unit_id)
        db.commit()
    association = f"/admin/academic/examination-bodies/{body_id}/countries/{country_id}"
    assert (
        author.client.put(API + association, headers=author.headers(), json={"status": "ACTIVE"}).status_code
        == 200
    )
    assert author.get(path).json()["body_in_institution_country_status"] == "ACTIVE"
    for route, object_id, field in (
        ("programme-offerings", offering_id, "offering_status"),
        ("institutions", institution_id, "institution_status"),
        ("countries", country_id, "institution_country_status"),
        ("units", unit_id, "unit_status"),
        ("programmes", programme_id, "programme_status"),
        ("examinations", data["examination_id"], "examination_status"),
        ("examination-bodies", body_id, "body_status"),
    ):
        assert author.patch(f"/admin/academic/{route}/{object_id}", {"status": "ARCHIVED"}).status_code == 200
        assert author.get(path).json()[field] == "ARCHIVED"
    assert (
        author.client.put(
            API + association, headers=author.headers(), json={"status": "ARCHIVED"}
        ).status_code
        == 200
    )
    assert author.get(path).json()["body_in_institution_country_status"] == "ARCHIVED"
    assert (
        put_link(author, data["examination_id"], combo["required_subject_ids"][0], "ARCHIVED").status_code
        == 200
    )
    assert (
        author.patch(
            f"/admin/academic/subjects/{combo['required_subject_ids'][1]}", {"status": "ARCHIVED"}
        ).status_code
        == 200
    )
    with SessionLocal() as db:
        db.execute(
            delete(ExaminationSubject).where(
                ExaminationSubject.examination_id == uuid.UUID(data["examination_id"]),
                ExaminationSubject.subject_id == uuid.UUID(combo["optional_subject_ids"][0]),
            )
        )
        db.commit()
    assert author.get(path).json()["inactive_or_unlinked_subject_count"] == 3
    assert reviewer.post(f"{COMBINATIONS}/{data['combination_id']}/archive").status_code == 200
    assert (
        reviewer.post(f"/admin/academic/admission-requirements/{combo['requirement_id']}/archive").status_code
        == 200
    )
    assert reviewer.post(f"{LINKS}/{link['id']}/archive").status_code == 200
    report = author.get(path).json()
    assert (report["link_status"], report["combination_status"], report["requirement_status"]) == (
        "ARCHIVED",
        "ARCHIVED",
        "ARCHIVED",
    )


def test_permissions_missing_and_legacy_snapshot(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    combo, data = setup_link(author, reviewer)
    link = author.post(LINKS, data).json()
    path = f"{LINKS}/{link['id']}/dependencies"
    assert client.get(API + path).status_code == 401
    assert make_customer(client).get(path).status_code == 403
    assert make_staff(client, ["editor"]).get(path).status_code == 403
    create_user("inspect-publisher@example.com", roles=["publisher"])
    token = login(client, "inspect-publisher@example.com")["access_token"]
    assert client.get(API + path, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert author.get(f"{LINKS}/{uuid.uuid4()}/dependencies").status_code == 404
    assert (
        client.get(API + f"/academic/combination-examinations/{link['id']}/dependencies").status_code == 404
    )
    legacy = author.post(COMBINATIONS, {**combo, "code": "LEGACY"}).json()
    with SessionLocal() as db:
        row = db.get(SubjectCombination, uuid.UUID(legacy["id"]))
        row.status, row.reviewed_by, row.reviewed_at = "APPROVED", reviewer.user_id, utcnow()
        db.commit()
    legacy_link = author.post(LINKS, {**data, "combination_id": legacy["id"]})
    assert legacy_link.status_code == 201
    assert (
        author.get(f"{LINKS}/{legacy_link.json()['id']}/dependencies").json()["combination_snapshot_present"]
        is False
    )


def test_inspection_has_fixed_query_count(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    combo, data = setup_link(author, reviewer)
    first = author.post(LINKS, data).json()
    for n in range(6):
        subject = author.post("/admin/academic/subjects", {"code": f"EXTRA-{n}", "name": f"Extra {n}"}).json()
        combo["required_subject_ids"].append(subject["id"])
        assert put_link(author, data["examination_id"], subject["id"], "ACTIVE").status_code == 200
    second_combo = author.post(COMBINATIONS, {**combo, "code": "TEN"}).json()
    assert reviewer.post(f"{COMBINATIONS}/{second_combo['id']}/approve").status_code == 200
    second = author.post(LINKS, {**data, "combination_id": second_combo["id"]}).json()

    def measure(link):
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = author.get(f"{LINKS}/{link['id']}/dependencies")
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200, response.text
        return len(statements), response.json()["subject_count"]

    small, large = measure(first), measure(second)
    assert small[1] == 4 and large[1] == 10 and small[0] == large[0]
