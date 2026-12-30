"""Database queries and atomic persistence for the academic catalogue."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, exists, select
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
    BodyCountry,
    Country,
    Examination,
    ExaminationBody,
    ExaminationSubject,
    Subject,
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


class AcademicEvidenceRepository:
    """Persistence operations for an evidence review within one transaction."""

    async def lock(self, db: AsyncSession, evidence_id: uuid.UUID) -> AcademicEvidence | None:
        return await db.get(AcademicEvidence, evidence_id, with_for_update=True)

    async def syllabus_exists(self, db: AsyncSession, syllabus_id: uuid.UUID) -> bool:
        return await db.get(SyllabusVersion, syllabus_id) is not None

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
            details={"owner_approved": True} if item.owner_approved else None,
        )
        await db.commit()
        return item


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
            db,
            action=action,
            actor_id=actor_id,
            resource_type="academic_syllabus",
            resource_id=syllabus.id,
            details={"owner_approved": True} if syllabus.owner_approved else None,
        )
        await db.commit()
        return syllabus


class AcademicRevalidationRepository:
    """Ordered persistence reads used by academic revalidation services."""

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
        column = {"SYLLABUS": AcademicEvidence.syllabus_id}[target_kind]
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

class AcademicRepository:
    """Academic catalogue persistence operations."""

    async def academic_evidence_list(self, db: AsyncSession, params: PageParams) -> dict:
        return await paginate(
            db,
            select(AcademicEvidence).order_by(AcademicEvidence.created_at.desc(), AcademicEvidence.id),
            params,
        )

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
        page = await paginate(db, stmt.order_by(Subject.name, Subject.id), params)
        if active_only and examination_id is not None:
            links = await db.execute(
                select(ExaminationSubject.subject_id, ExaminationSubject.display_name).where(
                    ExaminationSubject.examination_id == examination_id,
                    ExaminationSubject.display_name.is_not(None),
                )
            )
            names = {row.subject_id: row.display_name for row in links}
            page["items"] = [
                {"id": s.id, "code": s.code, "name": names.get(s.id, s.name), "status": s.status}
                for s in page["items"]
            ]
        return page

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

academic_repository = AcademicRepository()
