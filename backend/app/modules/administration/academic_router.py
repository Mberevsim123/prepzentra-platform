from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.exceptions import Forbidden
from app.core.schemas import Page, PageParams
from app.modules.academic import service
from app.modules.academic.schemas import (
    AcademicEvidenceIn,
    AcademicEvidenceOut,
    AdminExaminationOut,
    AssociationIn,
    AssociationOut,
    BodyIn,
    BodyOut,
    BodyUpdate,
    CountryIn,
    CountryOut,
    CountryUpdate,
    ExaminationIn,
    ExaminationSubjectOut,
    ExaminationUpdate,
    SubtopicIn,
    SubtopicOut,
    SyllabusIn,
    SyllabusOut,
    SyllabusSnapshotOut,
    SyllabusSnapshotSubtopicOut,
    SyllabusSnapshotTopicOut,
    SyllabusSubtopicOut,
    SyllabusTopicOut,
    TopicIn,
    TopicOut,
)

admin_router = APIRouter(prefix="/admin/academic", tags=["admin: academic catalogue"])


def require_evidence_permission(permission: str):
    async def dependency(principal: Principal = Depends(require_permission(permission))) -> Principal:
        if not principal.mfa_satisfied:
            raise Forbidden("MFA is required for academic evidence.", code="MFA_ENROLLMENT_REQUIRED")
        return principal

    return dependency


class AcademicAdministrationRoutes:
    @staticmethod
    @admin_router.get("/evidence", response_model=Page[AcademicEvidenceOut])
    async def list_academic_evidence(
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_evidence_permission("academic.evidence.read")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_list(db, params)

    @staticmethod
    @admin_router.post("/evidence", response_model=AcademicEvidenceOut, status_code=201)
    async def create_academic_evidence(
        body: AcademicEvidenceIn,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.submit")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_service.create(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.post("/evidence/{evidence_id}/attest", response_model=AcademicEvidenceOut)
    async def attest_academic_evidence(
        evidence_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_service.transition(
            db, evidence_id, principal.user.id, withdraw=False, is_owner=principal.is_super_admin
        )

    @staticmethod
    @admin_router.post("/evidence/{evidence_id}/withdraw", response_model=AcademicEvidenceOut)
    async def withdraw_academic_evidence(
        evidence_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_service.transition(
            db, evidence_id, principal.user.id, withdraw=True
        )

    @staticmethod
    @admin_router.get("/syllabus-versions", response_model=Page[SyllabusOut])
    async def list_syllabus_versions(
        params: PageParams = Depends(),
        examination_id: uuid.UUID | None = None,
        subject_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_versions(db, params, examination_id, subject_id)

    @staticmethod
    @admin_router.post("/syllabus-versions", response_model=SyllabusOut, status_code=201)
    async def create_syllabus_version(
        body: SyllabusIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_service.create(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.get("/syllabus-versions/{syllabus_id}/topics", response_model=Page[SyllabusTopicOut])
    async def list_syllabus_topics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_topics(db, params, syllabus_id)

    @staticmethod
    @admin_router.get("/syllabus-versions/{syllabus_id}/snapshot", response_model=SyllabusSnapshotOut)
    async def get_syllabus_snapshot(
        syllabus_id: uuid.UUID,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_snapshot(db, syllabus_id)

    @staticmethod
    @admin_router.get(
        "/syllabus-versions/{syllabus_id}/snapshot/topics", response_model=Page[SyllabusSnapshotTopicOut]
    )
    async def list_syllabus_snapshot_topics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_snapshot_topics(db, params, syllabus_id)

    @staticmethod
    @admin_router.get(
        "/syllabus-versions/{syllabus_id}/snapshot/subtopics",
        response_model=Page[SyllabusSnapshotSubtopicOut],
    )
    async def list_syllabus_snapshot_subtopics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        topic_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_snapshot_subtopics(db, params, syllabus_id, topic_id)

    @staticmethod
    @admin_router.get("/syllabus-versions/{syllabus_id}/subtopics", response_model=Page[SyllabusSubtopicOut])
    async def list_syllabus_subtopics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        topic_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_subtopics(db, params, syllabus_id, topic_id)

    @staticmethod
    @admin_router.put(
        "/syllabus-versions/{syllabus_id}/topics/{topic_id}/subtopics/{subtopic_id}", status_code=204
    )
    async def add_syllabus_subtopic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        subtopic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_subtopic(
            db, syllabus_id, topic_id, subtopic_id, principal.user.id, remove=False
        )

    @staticmethod
    @admin_router.delete(
        "/syllabus-versions/{syllabus_id}/topics/{topic_id}/subtopics/{subtopic_id}", status_code=204
    )
    async def remove_syllabus_subtopic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        subtopic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_subtopic(
            db, syllabus_id, topic_id, subtopic_id, principal.user.id, remove=True
        )

    @staticmethod
    @admin_router.put("/syllabus-versions/{syllabus_id}/topics/{topic_id}", status_code=204)
    async def add_syllabus_topic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_topic(
            db, syllabus_id, topic_id, principal.user.id, remove=False
        )

    @staticmethod
    @admin_router.delete("/syllabus-versions/{syllabus_id}/topics/{topic_id}", status_code=204)
    async def remove_syllabus_topic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_topic(db, syllabus_id, topic_id, principal.user.id, remove=True)

    @staticmethod
    @admin_router.post("/syllabus-versions/{syllabus_id}/approve", response_model=SyllabusOut)
    async def approve_syllabus(
        syllabus_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_service.transition(
            db, syllabus_id, principal.user.id, archive=False, is_owner=principal.is_super_admin
        )

    @staticmethod
    @admin_router.post("/syllabus-versions/{syllabus_id}/archive", response_model=SyllabusOut)
    async def archive_syllabus(
        syllabus_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_service.transition(db, syllabus_id, principal.user.id, archive=True)

    @staticmethod
    @admin_router.get("/topics", response_model=Page[TopicOut])
    async def admin_topics(
        params: PageParams = Depends(),
        subject_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.topics(db, params, active_only=False, subject_id=subject_id)

    @staticmethod
    @admin_router.post("/topics", response_model=TopicOut, status_code=201)
    async def create_topic(
        body: TopicIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "topic", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/topics/{topic_id}", response_model=TopicOut)
    async def update_topic(
        topic_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "topic", topic_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/subtopics", response_model=Page[SubtopicOut])
    async def admin_subtopics(
        params: PageParams = Depends(),
        topic_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.subtopics(db, params, active_only=False, topic_id=topic_id)

    @staticmethod
    @admin_router.post("/subtopics", response_model=SubtopicOut, status_code=201)
    async def create_subtopic(
        body: SubtopicIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "subtopic", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/subtopics/{subtopic_id}", response_model=SubtopicOut)
    async def update_subtopic(
        subtopic_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "subtopic", subtopic_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/subjects", response_model=Page[BodyOut])
    async def admin_subjects(
        params: PageParams = Depends(),
        examination_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.subjects(db, params, active_only=False, examination_id=examination_id)

    @staticmethod
    @admin_router.post("/subjects", response_model=BodyOut, status_code=201)
    async def create_subject(
        body: BodyIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "subject", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/subjects/{subject_id}", response_model=BodyOut)
    async def update_subject(
        subject_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "subject", subject_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/examinations/{examination_id}/subjects", response_model=Page[ExaminationSubjectOut])
    async def list_examination_subjects(
        examination_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.examination_subjects(db, params, examination_id)

    @staticmethod
    @admin_router.put(
        "/examinations/{examination_id}/subjects/{subject_id}", response_model=ExaminationSubjectOut
    )
    async def set_examination_subject(
        examination_id: uuid.UUID,
        subject_id: uuid.UUID,
        body: AssociationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.set_examination_subject(
            db, examination_id, subject_id, body.status, principal.user.id
        )

    @staticmethod
    @admin_router.get("/examinations", response_model=Page[AdminExaminationOut])
    async def admin_examinations(
        params: PageParams = Depends(),
        body_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.examinations(db, params, active_only=False, body_id=body_id)

    @staticmethod
    @admin_router.post("/examinations", response_model=AdminExaminationOut, status_code=201)
    async def create_examination(
        body: ExaminationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "examination", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/examinations/{examination_id}", response_model=AdminExaminationOut)
    async def update_examination(
        examination_id: uuid.UUID,
        body: ExaminationUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "examination", examination_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/countries", response_model=Page[CountryOut])
    async def admin_countries(
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.countries(db, params, active_only=False)

    @staticmethod
    @admin_router.post("/countries", response_model=CountryOut, status_code=201)
    async def create_country(
        body: CountryIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "country", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/countries/{country_id}", response_model=CountryOut)
    async def update_country(
        country_id: uuid.UUID,
        body: CountryUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "country", country_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/examination-bodies", response_model=Page[BodyOut])
    async def admin_bodies(
        params: PageParams = Depends(),
        country: str | None = Query(None, pattern=r"^[A-Z]{2}$"),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.bodies(db, params, active_only=False, country_code=country)

    @staticmethod
    @admin_router.post("/examination-bodies", response_model=BodyOut, status_code=201)
    async def create_body(
        body: BodyIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "body", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/examination-bodies/{body_id}", response_model=BodyOut)
    async def update_body(
        body_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "body", body_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/examination-bodies/{body_id}/countries", response_model=Page[AssociationOut])
    async def list_associations(
        body_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.associations(db, params, body_id)

    @staticmethod
    @admin_router.put("/examination-bodies/{body_id}/countries/{country_id}", response_model=AssociationOut)
    async def set_association(
        body_id: uuid.UUID,
        country_id: uuid.UUID,
        body: AssociationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.set_association(db, body_id, country_id, body.status, principal.user.id)
