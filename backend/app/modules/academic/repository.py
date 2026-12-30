"""Database queries and atomic persistence for the academic catalogue."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, delete, exists, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.exceptions import Conflict
from app.core.pagination import paginate
from app.core.schemas import PageParams
from app.core.time import utcnow
from app.modules.academic.models import (
    AcademicEvidence,
    AcademicInstitution,
    AcademicProgramme,
    AcademicUnit,
    AdmissionRequirement,
    AdmissionRuleSet,
    BodyCountry,
    CombinationExamination,
    CombinationSnapshot,
    CombinationSnapshotMember,
    Country,
    Examination,
    ExaminationBody,
    ExaminationSubject,
    ProgrammeOffering,
    Subject,
    SubjectCombination,
    SubjectCombinationMember,
    Subtopic,
    SyllabusSnapshot,
    SyllabusSnapshotSubtopic,
    SyllabusSnapshotTopic,
    SyllabusSubtopic,
    SyllabusTopic,
    SyllabusVersion,
    Topic,
)
from app.modules.audit import service as audit
from app.modules.catalogue.models import Institution


class AcademicEvidenceRepository:
    """Persistence operations for an evidence review within one transaction."""

    async def lock(self, db: AsyncSession, evidence_id: uuid.UUID) -> AcademicEvidence | None:
        return await db.get(AcademicEvidence, evidence_id, with_for_update=True)

    async def target_exists(self, db: AsyncSession, target_field: str, target_id: uuid.UUID) -> bool:
        models = {
            "syllabus_id": SyllabusVersion,
            "requirement_id": AdmissionRequirement,
            "combination_examination_id": CombinationExamination,
        }
        return await db.get(models[target_field], target_id) is not None

    async def create(self, db: AsyncSession, data: dict, actor_id: uuid.UUID) -> AcademicEvidence:
        item = AcademicEvidence(**data, created_by=actor_id)
        db.add(item)
        await db.flush()
        audit.record(
            db,
            action="academic.evidence.created",
            actor_id=actor_id,
            resource_type="academic_evidence",
            resource_id=item.id,
            details={"permitted_use": item.permitted_use},
        )
        await db.commit()
        return item

    async def save_review(
        self, db: AsyncSession, item: AcademicEvidence, actor_id: uuid.UUID, *, action: str
    ) -> AcademicEvidence:
        audit.record(
            db,
            action=action,
            actor_id=actor_id,
            resource_type="academic_evidence",
            resource_id=item.id,
        )
        await db.commit()
        return item


class AdmissionRuleSetRepository:
    """Lock and persist admission rule reviews in the caller's transaction."""

    def __init__(self, academic_repository: AcademicRepository):
        self.academic_repository = academic_repository

    async def lock(self, db: AsyncSession, item_id: uuid.UUID) -> AdmissionRuleSet | None:
        return await db.get(AdmissionRuleSet, item_id, with_for_update=True, populate_existing=True)

    async def lock_requirement(
        self, db: AsyncSession, requirement_id: uuid.UUID
    ) -> AdmissionRequirement | None:
        return await db.get(
            AdmissionRequirement, requirement_id, with_for_update=True, populate_existing=True
        )

    async def create(self, db: AsyncSession, data: dict, actor_id: uuid.UUID) -> AdmissionRuleSet:
        item = AdmissionRuleSet(**data, created_by=actor_id)
        db.add(item)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "This rule version already exists.", code="ADMISSION_RULE_VERSION_EXISTS"
                ) from exc
            raise
        audit.record(
            db,
            action="academic.admission_rule_set.created",
            actor_id=actor_id,
            resource_type="academic_admission_rule_set",
            resource_id=item.id,
            details={"requirement_id": str(item.requirement_id), "version": item.version},
        )
        await db.commit()
        return item

    async def lock_subjects(self, db: AsyncSession, subject_ids: list[uuid.UUID]) -> list[Subject]:
        return await self.academic_repository.lock_subjects(db, subject_ids) if subject_ids else []

    async def save_review(
        self,
        db: AsyncSession,
        item: AdmissionRuleSet,
        actor_id: uuid.UUID,
        *,
        action: str,
        details: dict | None,
    ) -> AdmissionRuleSet:
        audit.record(
            db,
            action=action,
            actor_id=actor_id,
            resource_type="academic_admission_rule_set",
            resource_id=item.id,
            details=details,
        )
        await db.commit()
        return item

    async def save_selection(
        self,
        db: AsyncSession,
        item: AdmissionRuleSet,
        actor_id: uuid.UUID,
        *,
        clear: bool,
        evidence_id: uuid.UUID | None,
    ) -> AdmissionRuleSet:
        audit.record(
            db,
            action="academic.admission_rule_set.selection_cleared"
            if clear
            else "academic.admission_rule_set.selected",
            actor_id=actor_id,
            resource_type="academic_admission_rule_set",
            resource_id=item.id,
            details={"requirement_evidence_id": str(evidence_id)} if evidence_id else None,
        )
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict("Another rule version is selected.", code="ADMISSION_RULE_SELECTED") from exc
            raise
        return item


class AdmissionRequirementRepository:
    """Persistence primitives for admission requirement review."""

    async def lock(self, db: AsyncSession, requirement_id: uuid.UUID) -> AdmissionRequirement | None:
        return await db.get(AdmissionRequirement, requirement_id, with_for_update=True)

    async def lock_offering(self, db: AsyncSession, offering_id: uuid.UUID) -> ProgrammeOffering | None:
        return await db.get(ProgrammeOffering, offering_id, with_for_update=True)

    async def save_review(
        self, db: AsyncSession, requirement: AdmissionRequirement, actor_id: uuid.UUID, *, action: str
    ) -> AdmissionRequirement:
        audit.record(
            db,
            action=action,
            actor_id=actor_id,
            resource_type="academic_admission_requirement",
            resource_id=requirement.id,
        )
        await db.commit()
        return requirement


class SyllabusRepository:
    """Locked reads and atomic persistence for syllabus workflows."""

    async def lock_syllabus(self, db: AsyncSession, syllabus_id: uuid.UUID):
        return await db.get(SyllabusVersion, syllabus_id, with_for_update=True)

    async def lock_association(self, db: AsyncSession, examination_id: uuid.UUID, subject_id: uuid.UUID):
        return await db.get(ExaminationSubject, (examination_id, subject_id), with_for_update=True)

    async def lock_topic(self, db: AsyncSession, topic_id: uuid.UUID):
        return await db.get(Topic, topic_id, with_for_update=True)

    async def lock_subtopic(self, db: AsyncSession, subtopic_id: uuid.UUID):
        return await db.get(Subtopic, subtopic_id, with_for_update=True)

    async def mapped_topic(self, db: AsyncSession, syllabus_id: uuid.UUID, topic_id: uuid.UUID):
        return await db.get(SyllabusTopic, (syllabus_id, topic_id))

    async def has_subtopics(self, db: AsyncSession, syllabus_id: uuid.UUID, topic_id: uuid.UUID) -> bool:
        return bool(
            await db.scalar(
                select(
                    exists().where(
                        SyllabusSubtopic.syllabus_id == syllabus_id, SyllabusSubtopic.topic_id == topic_id
                    )
                )
            )
        )

    async def eligible(self, db: AsyncSession, syllabus: SyllabusVersion) -> bool:
        return bool(
            await db.scalar(
                select(
                    academic_repository.visible_subject(
                        syllabus.subject_id, examination_id=syllabus.examination_id
                    )
                )
            )
        )

    async def lock_topics(self, db: AsyncSession, syllabus_id: uuid.UUID):
        return (
            await db.scalars(
                select(Topic)
                .join(SyllabusTopic, SyllabusTopic.topic_id == Topic.id)
                .where(SyllabusTopic.syllabus_id == syllabus_id)
                .order_by(Topic.id)
                .with_for_update(of=Topic)
            )
        ).all()

    async def lock_subtopics(self, db: AsyncSession, syllabus_id: uuid.UUID):
        return (
            await db.scalars(
                select(Subtopic)
                .join(SyllabusSubtopic, SyllabusSubtopic.subtopic_id == Subtopic.id)
                .where(SyllabusSubtopic.syllabus_id == syllabus_id)
                .order_by(Subtopic.id)
                .with_for_update(of=Subtopic)
            )
        ).all()

    async def create(self, db: AsyncSession, data: dict, actor_id: uuid.UUID):
        obj = SyllabusVersion(**data, created_by=actor_id)
        db.add(obj)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "This syllabus version already exists.", code="SYLLABUS_VERSION_EXISTS"
                ) from exc
            raise
        audit.record(
            db,
            action="academic.syllabus.created",
            actor_id=actor_id,
            resource_type="academic_syllabus",
            resource_id=obj.id,
            details={
                "examination_id": str(obj.examination_id),
                "subject_id": str(obj.subject_id),
                "version": obj.version,
            },
        )
        await db.commit()
        return obj

    async def write_topic(
        self,
        db: AsyncSession,
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        actor_id: uuid.UUID,
        *,
        remove: bool,
    ):
        if remove:
            await db.execute(
                delete(SyllabusTopic).where(
                    SyllabusTopic.syllabus_id == syllabus_id, SyllabusTopic.topic_id == topic_id
                )
            )
        else:
            now = utcnow()
            stmt = insert(SyllabusTopic).values(
                syllabus_id=syllabus_id, topic_id=topic_id, created_at=now, updated_at=now
            )
            await db.execute(
                stmt.on_conflict_do_nothing(
                    index_elements=[SyllabusTopic.syllabus_id, SyllabusTopic.topic_id]
                )
            )
        audit.record(
            db,
            action="academic.syllabus.topic_removed" if remove else "academic.syllabus.topic_added",
            actor_id=actor_id,
            resource_type="academic_syllabus",
            resource_id=syllabus_id,
            details={"topic_id": str(topic_id)},
        )
        await db.commit()

    async def write_subtopic(
        self,
        db: AsyncSession,
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        subtopic_id: uuid.UUID,
        actor_id: uuid.UUID,
        *,
        remove: bool,
    ):
        if remove:
            await db.execute(
                delete(SyllabusSubtopic).where(
                    SyllabusSubtopic.syllabus_id == syllabus_id,
                    SyllabusSubtopic.subtopic_id == subtopic_id,
                    SyllabusSubtopic.topic_id == topic_id,
                )
            )
        else:
            now = utcnow()
            stmt = insert(SyllabusSubtopic).values(
                syllabus_id=syllabus_id,
                topic_id=topic_id,
                subtopic_id=subtopic_id,
                created_at=now,
                updated_at=now,
            )
            await db.execute(
                stmt.on_conflict_do_nothing(
                    index_elements=[SyllabusSubtopic.syllabus_id, SyllabusSubtopic.subtopic_id]
                )
            )
        audit.record(
            db,
            action="academic.syllabus.subtopic_removed" if remove else "academic.syllabus.subtopic_added",
            actor_id=actor_id,
            resource_type="academic_syllabus",
            resource_id=syllabus_id,
            details={"topic_id": str(topic_id), "subtopic_id": str(subtopic_id)},
        )
        await db.commit()

    async def write_snapshot(self, db: AsyncSession, syllabus_id: uuid.UUID, topics, subtopics):
        db.add(SyllabusSnapshot(syllabus_id=syllabus_id))
        await db.flush()
        await db.execute(
            insert(SyllabusSnapshotTopic),
            [
                {"syllabus_id": syllabus_id, "topic_id": topic.id, "code": topic.code, "name": topic.name}
                for topic in topics
            ],
        )
        if subtopics:
            await db.execute(
                insert(SyllabusSnapshotSubtopic),
                [
                    {
                        "syllabus_id": syllabus_id,
                        "topic_id": item.topic_id,
                        "subtopic_id": item.id,
                        "code": item.code,
                        "name": item.name,
                    }
                    for item in subtopics
                ],
            )

    async def save_review(
        self, db: AsyncSession, syllabus: SyllabusVersion, actor_id: uuid.UUID, *, action: str
    ):
        audit.record(
            db, action=action, actor_id=actor_id, resource_type="academic_syllabus", resource_id=syllabus.id
        )
        await db.commit()
        return syllabus


class AcademicRevalidationRepository:
    """Ordered persistence reads used by academic revalidation services."""

    def __init__(self, academic_repository: AcademicRepository):
        self.academic_repository = academic_repository

    async def current_evidence(
        self,
        db: AsyncSession,
        *,
        target_kind: str,
        target_id: uuid.UUID,
        permitted_use: str,
        territory: str,
        now: datetime,
    ):
        column = {
            "SYLLABUS": AcademicEvidence.syllabus_id,
            "REQUIREMENT": AcademicEvidence.requirement_id,
            "COMBINATION_EXAMINATION": AcademicEvidence.combination_examination_id,
        }[target_kind]
        stmt = (
            select(AcademicEvidence)
            .where(
                column == target_id,
                AcademicEvidence.permitted_use == permitted_use,
                AcademicEvidence.territory == territory,
                AcademicEvidence.status == "ATTESTED",
                AcademicEvidence.valid_from <= now,
                AcademicEvidence.valid_until > now,
            )
            .order_by(AcademicEvidence.valid_until.desc(), AcademicEvidence.id)
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return await db.scalar(stmt)

    async def combination(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(SubjectCombination, item_id, with_for_update=True, populate_existing=True)

    async def requirement(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(AdmissionRequirement, item_id, with_for_update=True, populate_existing=True)

    async def examination(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(Examination, item_id, with_for_update=True, populate_existing=True)

    async def offering(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(ProgrammeOffering, item_id, with_for_update=True, populate_existing=True)

    async def institution(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(AcademicInstitution, item_id, with_for_update=True, populate_existing=True)

    async def programme(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(AcademicProgramme, item_id, with_for_update=True, populate_existing=True)

    async def unit(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(AcademicUnit, item_id, with_for_update=True, populate_existing=True)

    async def country(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(Country, item_id, with_for_update=True, populate_existing=True)

    async def body(self, db: AsyncSession, item_id: uuid.UUID):
        return await db.get(ExaminationBody, item_id, with_for_update=True, populate_existing=True)

    async def body_country(self, db: AsyncSession, body_id: uuid.UUID, country_id: uuid.UUID):
        return await db.get(BodyCountry, (body_id, country_id), with_for_update=True, populate_existing=True)

    async def members(self, db: AsyncSession, combination_id: uuid.UUID):
        return (
            await db.execute(
                select(SubjectCombinationMember.subject_id, SubjectCombinationMember.role)
                .where(SubjectCombinationMember.combination_id == combination_id)
                .order_by(SubjectCombinationMember.subject_id)
                .with_for_update()
            )
        ).all()

    async def associations(self, db: AsyncSession, examination_id: uuid.UUID, ids: list[uuid.UUID]):
        return (
            await db.scalars(
                select(ExaminationSubject)
                .where(
                    ExaminationSubject.examination_id == examination_id,
                    ExaminationSubject.subject_id.in_(ids),
                )
                .order_by(ExaminationSubject.subject_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()

    async def subjects(self, db: AsyncSession, ids: list[uuid.UUID]):
        return await self.academic_repository.lock_subjects(db, ids)

    async def link(self, db: AsyncSession, link_id: uuid.UUID):
        return await db.get(CombinationExamination, link_id, with_for_update=True, populate_existing=True)

    async def offering_country(self, db: AsyncSession, offering_id: uuid.UUID):
        return (
            await db.execute(
                select(Country.id, Country.code)
                .join(AcademicInstitution, AcademicInstitution.country_id == Country.id)
                .join(ProgrammeOffering, ProgrammeOffering.institution_id == AcademicInstitution.id)
                .where(ProgrammeOffering.id == offering_id)
            )
        ).one()

    async def snapshot(self, db: AsyncSession, combination_id: uuid.UUID):
        return await db.get(CombinationSnapshot, combination_id, populate_existing=True)

    async def snapshot_members(self, db: AsyncSession, combination_id: uuid.UUID):
        return (
            await db.execute(
                select(CombinationSnapshotMember.subject_id, CombinationSnapshotMember.role)
                .where(CombinationSnapshotMember.combination_id == combination_id)
                .order_by(CombinationSnapshotMember.subject_id)
            )
        ).all()

    async def evidences(self, db: AsyncSession, ids):
        return await self.academic_repository.lock_evidence_records(db, ids)


class AcademicRepository:
    """Academic catalogue persistence operations."""

    async def academic_evidence_list(self, db: AsyncSession, params: PageParams) -> dict:
        return await paginate(
            db,
            select(AcademicEvidence).order_by(AcademicEvidence.created_at.desc(), AcademicEvidence.id),
            params,
        )

    async def combination_examinations(
        self,
        db: AsyncSession,
        params: PageParams,
        combination_id: uuid.UUID | None,
        examination_id: uuid.UUID | None,
    ) -> dict:
        stmt = select(CombinationExamination)
        if combination_id is not None:
            stmt = stmt.where(CombinationExamination.combination_id == combination_id)
        if examination_id is not None:
            stmt = stmt.where(CombinationExamination.examination_id == examination_id)
        return await paginate(
            db, stmt.order_by(CombinationExamination.created_at.desc(), CombinationExamination.id), params
        )

    async def combination_dependency_inspection(self, db: AsyncSession, link_id: uuid.UUID) -> dict | None:
        members = (
            select(
                func.count(SubjectCombinationMember.subject_id).label("subject_count"),
                func.count(SubjectCombinationMember.subject_id)
                .filter(
                    or_(
                        Subject.status != "ACTIVE",
                        ExaminationSubject.status.is_(None),
                        ExaminationSubject.status != "ACTIVE",
                    )
                )
                .label("inactive_or_unlinked_subject_count"),
            )
            .select_from(SubjectCombinationMember)
            .join(Subject, Subject.id == SubjectCombinationMember.subject_id)
            .outerjoin(
                ExaminationSubject,
                and_(
                    ExaminationSubject.subject_id == SubjectCombinationMember.subject_id,
                    ExaminationSubject.examination_id == CombinationExamination.examination_id,
                ),
            )
            .where(SubjectCombinationMember.combination_id == CombinationExamination.combination_id)
            .correlate(CombinationExamination)
            .lateral()
        )
        snapshot_exists = exists(
            select(CombinationSnapshot.combination_id).where(
                CombinationSnapshot.combination_id == CombinationExamination.combination_id
            )
        ).correlate(CombinationExamination)
        stmt = (
            select(
                CombinationExamination.id.label("link_id"),
                CombinationExamination.status.label("link_status"),
                SubjectCombination.status.label("combination_status"),
                AdmissionRequirement.status.label("requirement_status"),
                ProgrammeOffering.status.label("offering_status"),
                AcademicInstitution.status.label("institution_status"),
                Country.status.label("institution_country_status"),
                AcademicUnit.status.label("unit_status"),
                AcademicProgramme.status.label("programme_status"),
                Examination.status.label("examination_status"),
                ExaminationBody.status.label("body_status"),
                BodyCountry.status.label("body_in_institution_country_status"),
                members.c.subject_count,
                members.c.inactive_or_unlinked_subject_count,
                snapshot_exists.label("combination_snapshot_present"),
            )
            .select_from(CombinationExamination)
            .join(SubjectCombination, SubjectCombination.id == CombinationExamination.combination_id)
            .join(AdmissionRequirement, AdmissionRequirement.id == SubjectCombination.requirement_id)
            .join(ProgrammeOffering, ProgrammeOffering.id == AdmissionRequirement.offering_id)
            .join(AcademicInstitution, AcademicInstitution.id == ProgrammeOffering.institution_id)
            .join(Country, Country.id == AcademicInstitution.country_id)
            .outerjoin(AcademicUnit, AcademicUnit.id == ProgrammeOffering.unit_id)
            .join(AcademicProgramme, AcademicProgramme.id == ProgrammeOffering.programme_id)
            .join(Examination, Examination.id == CombinationExamination.examination_id)
            .join(ExaminationBody, ExaminationBody.id == Examination.body_id)
            .outerjoin(
                BodyCountry,
                and_(BodyCountry.body_id == ExaminationBody.id, BodyCountry.country_id == Country.id),
            )
            .join(members, true())
            .where(CombinationExamination.id == link_id)
        )
        result = (await db.execute(stmt)).mappings().one_or_none()
        return dict(result) if result is not None else None

    async def lock_examination_for_selection(self, db: AsyncSession, examination_id: uuid.UUID):
        return await db.get(
            Examination, examination_id, with_for_update={"read": True}, populate_existing=True
        )

    async def lock_body_for_selection(self, db: AsyncSession, body_id: uuid.UUID):
        return await db.get(ExaminationBody, body_id, with_for_update={"read": True}, populate_existing=True)

    async def lock_selection_associations(
        self, db: AsyncSession, examination_id: uuid.UUID, subject_ids: list[uuid.UUID]
    ):
        return (
            await db.scalars(
                select(ExaminationSubject)
                .where(
                    ExaminationSubject.examination_id == examination_id,
                    ExaminationSubject.subject_id.in_(subject_ids),
                )
                .order_by(ExaminationSubject.subject_id)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
        ).all()

    async def lock_selection_subjects(self, db: AsyncSession, subject_ids: list[uuid.UUID]):
        return (
            await db.scalars(
                select(Subject)
                .where(Subject.id.in_(subject_ids))
                .order_by(Subject.id)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
        ).all()

    async def create_combination_examination(
        self, db: AsyncSession, data: dict, actor_id: uuid.UUID
    ) -> CombinationExamination:
        link = CombinationExamination(**data, created_by=actor_id)
        db.add(link)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "This combination examination version already exists.",
                    code="COMBINATION_EXAM_VERSION_EXISTS",
                ) from exc
            raise
        audit.record(
            db,
            action="academic.combination_examination.created",
            actor_id=actor_id,
            resource_type="academic_combination_examination",
            resource_id=link.id,
            details={
                "combination_id": str(link.combination_id),
                "examination_id": str(link.examination_id),
                "version": link.version,
            },
        )
        await db.commit()
        return link

    async def lock_combination_examination(self, db: AsyncSession, link_id: uuid.UUID):
        return await db.get(CombinationExamination, link_id, with_for_update=True)

    async def save_combination_examination_review(
        self, db: AsyncSession, link: CombinationExamination, actor_id: uuid.UUID, *, archive: bool
    ) -> CombinationExamination:
        audit.record(
            db,
            action="academic.combination_examination.archived"
            if archive
            else "academic.combination_examination.approved",
            actor_id=actor_id,
            resource_type="academic_combination_examination",
            resource_id=link.id,
        )
        await db.commit()
        return link

    async def admission_rule_sets(
        self, db: AsyncSession, params: PageParams, requirement_id: uuid.UUID | None
    ) -> dict:
        stmt = select(AdmissionRuleSet)
        if requirement_id is not None:
            stmt = stmt.where(AdmissionRuleSet.requirement_id == requirement_id)
        return await paginate(
            db, stmt.order_by(AdmissionRuleSet.created_at.desc(), AdmissionRuleSet.id), params
        )

    async def lock_combination_for_selection(self, db: AsyncSession, link_id: uuid.UUID):
        return await db.get(CombinationExamination, link_id, with_for_update=True, populate_existing=True)

    async def lock_evidence_records(self, db: AsyncSession, evidence_ids):
        return (
            await db.scalars(
                select(AcademicEvidence)
                .where(AcademicEvidence.id.in_(evidence_ids))
                .order_by(AcademicEvidence.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()

    async def save_combination_selection(
        self,
        db: AsyncSession,
        link: CombinationExamination,
        actor_id: uuid.UUID,
        *,
        clear: bool,
        details: dict | None,
    ):
        audit.record(
            db,
            action="academic.combination_examination.selection_cleared"
            if clear
            else "academic.combination_examination.selected",
            actor_id=actor_id,
            resource_type="academic_combination_examination",
            resource_id=link.id,
            details=details,
        )
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "Another version is already selected for this scope.",
                    code="COMBINATION_EXAM_SCOPE_SELECTED",
                ) from exc
            raise
        return link

    async def _combination_views(
        self, db: AsyncSession, combinations: list[SubjectCombination]
    ) -> list[dict]:
        if not combinations:
            return []
        ids = [combination.id for combination in combinations]
        members = (
            await db.execute(
                select(
                    SubjectCombinationMember.combination_id,
                    SubjectCombinationMember.subject_id,
                    SubjectCombinationMember.role,
                )
                .where(SubjectCombinationMember.combination_id.in_(ids))
                .order_by(SubjectCombinationMember.subject_id)
            )
        ).all()
        groups = {cid: {"required_subject_ids": [], "optional_subject_ids": []} for cid in ids}
        for cid, subject_id, role in members:
            groups[cid]["required_subject_ids" if role == "REQUIRED" else "optional_subject_ids"].append(
                subject_id
            )
        return [
            {
                "id": c.id,
                "requirement_id": c.requirement_id,
                "code": c.code,
                "optional_count": c.optional_count,
                "status": c.status,
                "created_by": c.created_by,
                "reviewed_by": c.reviewed_by,
                "reviewed_at": c.reviewed_at,
                **groups[c.id],
            }
            for c in combinations
        ]

    async def subject_combinations(
        self, db: AsyncSession, params: PageParams, requirement_id: uuid.UUID | None
    ) -> dict:
        stmt = select(SubjectCombination)
        if requirement_id is not None:
            stmt = stmt.where(SubjectCombination.requirement_id == requirement_id)
        page = await paginate(
            db, stmt.order_by(SubjectCombination.created_at.desc(), SubjectCombination.id), params
        )
        page["items"] = await self._combination_views(db, page["items"])
        return page

    async def lock_subjects(self, db: AsyncSession, subject_ids: list[uuid.UUID]) -> list[Subject]:
        subjects = (
            await db.scalars(
                select(Subject)
                .where(Subject.id.in_(subject_ids))
                .order_by(Subject.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()
        return list(subjects)

    async def create_subject_combination(self, db: AsyncSession, data: dict, actor_id: uuid.UUID) -> dict:
        required = data["required_subject_ids"]
        optional = data["optional_subject_ids"]
        combination = SubjectCombination(
            requirement_id=data["requirement_id"],
            code=data["code"],
            optional_count=data["optional_count"],
            created_by=actor_id,
        )
        db.add(combination)
        try:
            await db.flush()
            db.add_all(
                [
                    SubjectCombinationMember(combination_id=combination.id, subject_id=sid, role=role)
                    for role, group in (("REQUIRED", required), ("OPTIONAL", optional))
                    for sid in group
                ]
            )
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "This subject combination code already exists.", code="SUBJECT_COMBINATION_EXISTS"
                ) from exc
            raise
        audit.record(
            db,
            action="academic.subject_combination.created",
            actor_id=actor_id,
            resource_type="academic_subject_combination",
            resource_id=combination.id,
            details={"requirement_id": str(combination.requirement_id), "code": combination.code},
        )
        await db.commit()
        return (await self._combination_views(db, [combination]))[0]

    async def lock_subject_combination(self, db: AsyncSession, combination_id: uuid.UUID):
        return await db.get(SubjectCombination, combination_id, with_for_update=True)

    async def combination_members(self, db: AsyncSession, combination_id: uuid.UUID):
        return (
            await db.execute(
                select(SubjectCombinationMember.subject_id, SubjectCombinationMember.role).where(
                    SubjectCombinationMember.combination_id == combination_id
                )
            )
        ).all()

    async def create_combination_snapshot(
        self, db: AsyncSession, combination: SubjectCombination, members, subjects
    ):
        roles = dict(members)
        db.add(CombinationSnapshot(combination_id=combination.id, optional_count=combination.optional_count))
        await db.flush()
        await db.execute(
            insert(CombinationSnapshotMember),
            [
                {
                    "combination_id": combination.id,
                    "subject_id": subject.id,
                    "role": roles[subject.id],
                    "code": subject.code,
                    "name": subject.name,
                }
                for subject in subjects
            ],
        )

    async def save_subject_combination_review(
        self, db: AsyncSession, combination: SubjectCombination, actor_id: uuid.UUID, *, archive: bool
    ) -> dict:
        audit.record(
            db,
            action="academic.subject_combination.archived"
            if archive
            else "academic.subject_combination.approved",
            actor_id=actor_id,
            resource_type="academic_subject_combination",
            resource_id=combination.id,
        )
        await db.commit()
        return (await self._combination_views(db, [combination]))[0]

    async def combination_snapshot(
        self, db: AsyncSession, combination_id: uuid.UUID
    ) -> CombinationSnapshot | None:
        return await db.get(CombinationSnapshot, combination_id)

    async def combination_snapshot_members(
        self, db: AsyncSession, params: PageParams, combination_id: uuid.UUID
    ) -> dict:
        stmt = (
            select(CombinationSnapshotMember)
            .where(CombinationSnapshotMember.combination_id == combination_id)
            .order_by(CombinationSnapshotMember.subject_id)
        )
        return await paginate(db, stmt, params)

    async def admission_requirements(
        self, db: AsyncSession, params: PageParams, offering_id: uuid.UUID | None
    ) -> dict:
        stmt = select(AdmissionRequirement)
        if offering_id is not None:
            stmt = stmt.where(AdmissionRequirement.offering_id == offering_id)
        return await paginate(
            db, stmt.order_by(AdmissionRequirement.created_at.desc(), AdmissionRequirement.id), params
        )

    async def create_admission_requirement(
        self, db: AsyncSession, data: dict, actor_id: uuid.UUID
    ) -> AdmissionRequirement:
        requirement = AdmissionRequirement(**data, created_by=actor_id)
        db.add(requirement)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "This admission requirement version already exists.", code="ADMISSION_VERSION_EXISTS"
                ) from exc
            raise
        audit.record(
            db,
            action="academic.admission_requirement.created",
            actor_id=actor_id,
            resource_type="academic_admission_requirement",
            resource_id=requirement.id,
            details={
                "offering_id": str(requirement.offering_id),
                "cycle": requirement.cycle,
                "entry_route": requirement.entry_route,
                "version": requirement.version,
            },
        )
        await db.commit()
        return requirement

    async def lock_requirement(
        self, db: AsyncSession, requirement_id: uuid.UUID
    ) -> AdmissionRequirement | None:
        return await db.get(AdmissionRequirement, requirement_id, with_for_update=True)

    async def save_requirement_selection(
        self,
        db: AsyncSession,
        requirement: AdmissionRequirement,
        actor_id: uuid.UUID,
        *,
        clear: bool,
        evidence_id: uuid.UUID | None,
    ) -> AdmissionRequirement:
        audit.record(
            db,
            action="academic.admission_requirement.selection_cleared"
            if clear
            else "academic.admission_requirement.selected",
            actor_id=actor_id,
            resource_type="academic_admission_requirement",
            resource_id=requirement.id,
            details={"evidence_id": str(evidence_id)} if evidence_id else None,
        )
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "Another version is already selected for this scope.", code="ADMISSION_SCOPE_SELECTED"
                ) from exc
            raise
        return requirement

    async def programme_offerings(
        self,
        db: AsyncSession,
        params: PageParams,
        institution_id: uuid.UUID | None,
        programme_id: uuid.UUID | None,
    ) -> dict:
        stmt = select(ProgrammeOffering)
        if institution_id is not None:
            stmt = stmt.where(ProgrammeOffering.institution_id == institution_id)
        if programme_id is not None:
            stmt = stmt.where(ProgrammeOffering.programme_id == programme_id)
        return await paginate(db, stmt.order_by(ProgrammeOffering.name, ProgrammeOffering.id), params)

    async def lock_institution(self, db: AsyncSession, institution_id: uuid.UUID):
        return await db.get(AcademicInstitution, institution_id, with_for_update=True)

    async def lock_programme(self, db: AsyncSession, programme_id: uuid.UUID):
        return await db.get(AcademicProgramme, programme_id, with_for_update=True)

    async def lock_unit(self, db: AsyncSession, unit_id: uuid.UUID):
        return await db.get(AcademicUnit, unit_id, with_for_update=True)

    async def lock_offering(self, db: AsyncSession, offering_id: uuid.UUID):
        return await db.get(ProgrammeOffering, offering_id, with_for_update=True)

    async def create_programme_offering(
        self, db: AsyncSession, data: dict, actor_id: uuid.UUID
    ) -> ProgrammeOffering:
        offering = ProgrammeOffering(**data)
        db.add(offering)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "An offering with this code already exists for this institution.",
                    code="ACADEMIC_OFFERING_EXISTS",
                ) from exc
            raise
        audit.record(
            db,
            action="academic.offering.created",
            actor_id=actor_id,
            resource_type="academic_offering",
            resource_id=offering.id,
            details={
                "institution_id": str(offering.institution_id),
                "programme_id": str(offering.programme_id),
                "code": offering.code,
            },
        )
        await db.commit()
        return offering

    async def update_programme_offering(
        self, db: AsyncSession, offering: ProgrammeOffering, data: dict, actor_id: uuid.UUID
    ) -> ProgrammeOffering:
        for field, value in data.items():
            setattr(offering, field, value)
        audit.record(
            db,
            action="academic.offering.updated",
            actor_id=actor_id,
            resource_type="academic_offering",
            resource_id=offering.id,
            details={"fields": sorted(data)},
        )
        await db.commit()
        return offering

    async def academic_programmes(self, db: AsyncSession, params: PageParams) -> dict:
        return await paginate(
            db, select(AcademicProgramme).order_by(AcademicProgramme.name, AcademicProgramme.id), params
        )

    async def create_academic_programme(
        self, db: AsyncSession, data: dict, actor_id: uuid.UUID
    ) -> AcademicProgramme:
        programme = AcademicProgramme(**data)
        db.add(programme)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "A programme with this code already exists.", code="ACADEMIC_PROGRAMME_EXISTS"
                ) from exc
            raise
        audit.record(
            db,
            action="academic.programme.created",
            actor_id=actor_id,
            resource_type="academic_programme",
            resource_id=programme.id,
            details={"code": programme.code},
        )
        await db.commit()
        return programme

    async def update_academic_programme(
        self, db: AsyncSession, programme: AcademicProgramme, data: dict, actor_id: uuid.UUID
    ) -> AcademicProgramme:
        for field, value in data.items():
            setattr(programme, field, value)
        audit.record(
            db,
            action="academic.programme.updated",
            actor_id=actor_id,
            resource_type="academic_programme",
            resource_id=programme.id,
            details={"fields": sorted(data)},
        )
        await db.commit()
        return programme

    async def countries(self, db: AsyncSession, params: PageParams, *, active_only: bool) -> dict:
        stmt = select(Country)
        if active_only:
            stmt = stmt.where(Country.status == "ACTIVE")
        return await paginate(db, stmt.order_by(Country.name, Country.id), params)

    async def bodies(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, country_code: str | None
    ) -> dict:
        eligible = (
            select(BodyCountry.body_id)
            .join(Country, Country.id == BodyCountry.country_id)
            .where(BodyCountry.body_id == ExaminationBody.id)
        )
        if active_only:
            eligible = eligible.where(BodyCountry.status == "ACTIVE", Country.status == "ACTIVE")
        if country_code:
            eligible = eligible.where(Country.code == country_code)
        stmt = select(ExaminationBody)
        if active_only:
            stmt = stmt.where(ExaminationBody.status == "ACTIVE")
        if active_only or country_code:
            stmt = stmt.where(exists(eligible))
        return await paginate(db, stmt.order_by(ExaminationBody.name, ExaminationBody.id), params)

    async def associations(self, db: AsyncSession, params: PageParams, body_id: uuid.UUID) -> dict:
        stmt = select(BodyCountry).where(BodyCountry.body_id == body_id).order_by(BodyCountry.country_id)
        return await paginate(db, stmt, params)

    async def examinations(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, body_id: uuid.UUID | None
    ) -> dict:
        stmt = select(Examination)
        if body_id is not None:
            stmt = stmt.where(Examination.body_id == body_id)
        if active_only:
            eligible_country = (
                select(BodyCountry.body_id)
                .join(Country, Country.id == BodyCountry.country_id)
                .where(
                    BodyCountry.body_id == Examination.body_id,
                    BodyCountry.status == "ACTIVE",
                    Country.status == "ACTIVE",
                )
            )
            stmt = stmt.join(ExaminationBody, ExaminationBody.id == Examination.body_id).where(
                Examination.status == "ACTIVE", ExaminationBody.status == "ACTIVE", exists(eligible_country)
            )
        return await paginate(db, stmt.order_by(Examination.name, Examination.id), params)

    async def get_catalogue_reference(self, db: AsyncSession, model, item_id: uuid.UUID):
        return await db.get(model, item_id)

    async def lock_catalogue_reference(self, db: AsyncSession, model, item_id: uuid.UUID):
        return await db.get(model, item_id, with_for_update=True)

    async def subjects(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, examination_id: uuid.UUID | None
    ) -> dict:
        stmt = select(Subject)
        if active_only:
            stmt = stmt.where(self.visible_subject(Subject.id, examination_id=examination_id))
        elif examination_id is not None:
            stmt = stmt.where(
                exists(
                    select(ExaminationSubject.subject_id).where(
                        ExaminationSubject.subject_id == Subject.id,
                        ExaminationSubject.examination_id == examination_id,
                    )
                )
            )
        return await paginate(db, stmt.order_by(Subject.name, Subject.id), params)

    async def examination_subjects(
        self, db: AsyncSession, params: PageParams, examination_id: uuid.UUID
    ) -> dict:
        stmt = (
            select(ExaminationSubject)
            .where(ExaminationSubject.examination_id == examination_id)
            .order_by(ExaminationSubject.subject_id)
        )
        return await paginate(db, stmt, params)

    def visible_subject(self, subject_id, *, examination_id: uuid.UUID | None = None):
        subject = aliased(Subject)
        stmt = (
            select(subject.id)
            .join(ExaminationSubject, ExaminationSubject.subject_id == subject.id)
            .join(Examination, Examination.id == ExaminationSubject.examination_id)
            .join(ExaminationBody, ExaminationBody.id == Examination.body_id)
            .join(BodyCountry, BodyCountry.body_id == ExaminationBody.id)
            .join(Country, Country.id == BodyCountry.country_id)
            .where(
                subject.id == subject_id,
                subject.status == "ACTIVE",
                ExaminationSubject.status == "ACTIVE",
                Examination.status == "ACTIVE",
                ExaminationBody.status == "ACTIVE",
                BodyCountry.status == "ACTIVE",
                Country.status == "ACTIVE",
            )
        )
        if examination_id is not None:
            stmt = stmt.where(ExaminationSubject.examination_id == examination_id)
        return exists(stmt)

    async def topics(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, subject_id: uuid.UUID | None
    ) -> dict:
        stmt = select(Topic)
        if subject_id is not None:
            stmt = stmt.where(Topic.subject_id == subject_id)
        if active_only:
            stmt = stmt.where(Topic.status == "ACTIVE", self.visible_subject(Topic.subject_id))
        return await paginate(db, stmt.order_by(Topic.name, Topic.id), params)

    async def subtopics(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, topic_id: uuid.UUID | None
    ) -> dict:
        stmt = select(Subtopic)
        if topic_id is not None:
            stmt = stmt.where(Subtopic.topic_id == topic_id)
        if active_only:
            stmt = stmt.join(Topic, Topic.id == Subtopic.topic_id).where(
                Subtopic.status == "ACTIVE", Topic.status == "ACTIVE", self.visible_subject(Topic.subject_id)
            )
        return await paginate(db, stmt.order_by(Subtopic.name, Subtopic.id), params)

    async def set_examination_subject(
        self,
        db: AsyncSession,
        examination_id: uuid.UUID,
        subject_id: uuid.UUID,
        status: str,
        actor_id: uuid.UUID,
    ) -> ExaminationSubject:
        now = utcnow()
        stmt = insert(ExaminationSubject).values(
            examination_id=examination_id,
            subject_id=subject_id,
            status=status,
            created_at=now,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[ExaminationSubject.examination_id, ExaminationSubject.subject_id],
            set_={"status": status, "updated_at": now},
        )
        association = (await db.scalars(stmt.returning(ExaminationSubject))).one()
        audit.record(
            db,
            action="academic.examination_subject.updated",
            actor_id=actor_id,
            resource_type="academic_examination_subject",
            resource_id=examination_id,
            details={"subject_id": str(subject_id), "status": status},
        )
        await db.commit()
        return association

    async def create(
        self,
        db: AsyncSession,
        model: type[Country]
        | type[ExaminationBody]
        | type[Examination]
        | type[Subject]
        | type[Topic]
        | type[Subtopic],
        data: dict,
        actor_id: uuid.UUID,
    ) -> Country | ExaminationBody | Examination | Subject | Topic | Subtopic:
        obj = model(**data)
        db.add(obj)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "An entry with this code already exists.", code="ACADEMIC_CODE_EXISTS"
                ) from exc
            raise
        audit.record(
            db,
            action=f"academic.{model.__tablename__}.created",
            actor_id=actor_id,
            resource_type=model.__tablename__,
            resource_id=obj.id,
            details={"code": obj.code},
        )
        await db.commit()
        return obj

    async def update(
        self,
        db: AsyncSession,
        model: type[Country]
        | type[ExaminationBody]
        | type[Examination]
        | type[Subject]
        | type[Topic]
        | type[Subtopic],
        obj: Country | ExaminationBody | Examination | Subject | Topic | Subtopic,
        data: dict,
        actor_id: uuid.UUID,
    ) -> Country | ExaminationBody | Examination | Subject | Topic | Subtopic:
        for key, value in data.items():
            setattr(obj, key, value)
        audit.record(
            db,
            action=f"academic.{model.__tablename__}.updated",
            actor_id=actor_id,
            resource_type=model.__tablename__,
            resource_id=obj.id,
            details={"fields": sorted(data)},
        )
        await db.commit()
        return obj

    async def set_association(
        self, db: AsyncSession, body_id: uuid.UUID, country_id: uuid.UUID, status: str, actor_id: uuid.UUID
    ) -> BodyCountry:
        now = utcnow()
        stmt = insert(BodyCountry).values(
            body_id=body_id, country_id=country_id, status=status, created_at=now, updated_at=now
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[BodyCountry.body_id, BodyCountry.country_id],
            set_={"status": status, "updated_at": now},
        )
        association = (await db.scalars(stmt.returning(BodyCountry))).one()
        audit.record(
            db,
            action="academic.body_country.updated",
            actor_id=actor_id,
            resource_type="academic_body_country",
            resource_id=body_id,
            details={"country_id": str(country_id), "status": status},
        )
        await db.commit()
        return association

    async def syllabus_versions(
        self,
        db: AsyncSession,
        params: PageParams,
        examination_id: uuid.UUID | None,
        subject_id: uuid.UUID | None,
    ) -> dict:
        stmt = select(SyllabusVersion)
        if examination_id is not None:
            stmt = stmt.where(SyllabusVersion.examination_id == examination_id)
        if subject_id is not None:
            stmt = stmt.where(SyllabusVersion.subject_id == subject_id)
        return await paginate(
            db, stmt.order_by(SyllabusVersion.created_at.desc(), SyllabusVersion.id), params
        )

    async def syllabus_topics(self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID) -> dict:
        stmt = (
            select(SyllabusTopic)
            .where(SyllabusTopic.syllabus_id == syllabus_id)
            .order_by(SyllabusTopic.topic_id)
        )
        return await paginate(db, stmt, params)

    async def syllabus_snapshot(self, db: AsyncSession, syllabus_id: uuid.UUID) -> SyllabusSnapshot | None:
        return await db.get(SyllabusSnapshot, syllabus_id)

    async def syllabus_snapshot_topics(
        self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID
    ) -> dict:
        stmt = (
            select(SyllabusSnapshotTopic)
            .where(SyllabusSnapshotTopic.syllabus_id == syllabus_id)
            .order_by(SyllabusSnapshotTopic.topic_id)
        )
        return await paginate(db, stmt, params)

    async def syllabus_snapshot_subtopics(
        self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID, topic_id: uuid.UUID | None
    ) -> dict:
        stmt = select(SyllabusSnapshotSubtopic).where(SyllabusSnapshotSubtopic.syllabus_id == syllabus_id)
        if topic_id is not None:
            stmt = stmt.where(SyllabusSnapshotSubtopic.topic_id == topic_id)
        return await paginate(
            db, stmt.order_by(SyllabusSnapshotSubtopic.topic_id, SyllabusSnapshotSubtopic.subtopic_id), params
        )

    async def syllabus_subtopics(
        self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID, topic_id: uuid.UUID | None
    ) -> dict:
        stmt = select(SyllabusSubtopic).where(SyllabusSubtopic.syllabus_id == syllabus_id)
        if topic_id is not None:
            stmt = stmt.where(SyllabusSubtopic.topic_id == topic_id)
        return await paginate(
            db, stmt.order_by(SyllabusSubtopic.topic_id, SyllabusSubtopic.subtopic_id), params
        )

    async def academic_institutions(
        self, db: AsyncSession, params: PageParams, country_id: uuid.UUID | None
    ) -> dict:
        stmt = select(AcademicInstitution)
        if country_id is not None:
            stmt = stmt.where(AcademicInstitution.country_id == country_id)
        return await paginate(db, stmt.order_by(AcademicInstitution.name, AcademicInstitution.id), params)

    async def lock_marketplace_institution(self, db: AsyncSession, institution_id: uuid.UUID):
        return await db.get(Institution, institution_id, with_for_update=True)

    async def lock_country(self, db: AsyncSession, country_id: uuid.UUID):
        return await db.get(Country, country_id, with_for_update=True)

    async def _flush_academic_institution(self, db: AsyncSession) -> None:
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "The institution code or marketplace link already exists.",
                    code="ACADEMIC_INSTITUTION_EXISTS",
                ) from exc
            raise

    async def create_academic_institution(
        self, db: AsyncSession, data: dict, actor_id: uuid.UUID
    ) -> AcademicInstitution:
        institution = AcademicInstitution(**data)
        db.add(institution)
        await self._flush_academic_institution(db)
        audit.record(
            db,
            action="academic.institution.created",
            actor_id=actor_id,
            resource_type="academic_institution",
            resource_id=institution.id,
            details={"country_id": str(institution.country_id), "code": institution.code},
        )
        await db.commit()
        return institution

    async def update_academic_institution(
        self, db: AsyncSession, institution: AcademicInstitution, data: dict, actor_id: uuid.UUID
    ) -> AcademicInstitution:
        for field, value in data.items():
            setattr(institution, field, value)
        await self._flush_academic_institution(db)
        audit.record(
            db,
            action="academic.institution.updated",
            actor_id=actor_id,
            resource_type="academic_institution",
            resource_id=institution.id,
            details={"fields": sorted(data)},
        )
        await db.commit()
        return institution

    async def academic_units(
        self, db: AsyncSession, params: PageParams, institution_id: uuid.UUID | None
    ) -> dict:
        stmt = select(AcademicUnit)
        if institution_id is not None:
            stmt = stmt.where(AcademicUnit.institution_id == institution_id)
        return await paginate(db, stmt.order_by(AcademicUnit.name, AcademicUnit.id), params)

    async def create_academic_unit(self, db: AsyncSession, data: dict, actor_id: uuid.UUID) -> AcademicUnit:
        unit = AcademicUnit(**data)
        db.add(unit)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise Conflict(
                    "A unit with this code already exists for this institution.", code="ACADEMIC_UNIT_EXISTS"
                ) from exc
            raise
        audit.record(
            db,
            action="academic.unit.created",
            actor_id=actor_id,
            resource_type="academic_unit",
            resource_id=unit.id,
            details={"institution_id": str(unit.institution_id), "code": unit.code},
        )
        await db.commit()
        return unit

    async def update_academic_unit(
        self, db: AsyncSession, unit: AcademicUnit, data: dict, actor_id: uuid.UUID
    ) -> AcademicUnit:
        for field, value in data.items():
            setattr(unit, field, value)
        audit.record(
            db,
            action="academic.unit.updated",
            actor_id=actor_id,
            resource_type="academic_unit",
            resource_id=unit.id,
            details={"fields": sorted(data)},
        )
        await db.commit()
        return unit


academic_repository = AcademicRepository()
