"""Academic catalogue policies and orchestration.

Persistence and transaction handling are isolated in the academic repository.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound
from app.core.schemas import PageParams
from app.core.time import utcnow
from app.modules.academic import repository
from app.modules.academic.models import (
    Country,
    Examination,
    ExaminationBody,
    Subject,
    Subtopic,
    SyllabusVersion,
    Topic,
)
from app.modules.academic.schemas import (
    AcademicEvidenceIn,
    AcademicEvidenceScope,
)

# Route handlers choose these fixed domain kinds; request data never selects an ORM model.
_MODELS = {
    "country": Country,
    "body": ExaminationBody,
    "examination": Examination,
    "subject": Subject,
    "topic": Topic,
    "subtopic": Subtopic,
}
_CREATE_FIELDS = {
    "country": {"code", "name"},
    "body": {"code", "name"},
    "examination": {"body_id", "code", "name"},
    "subject": {"code", "name"},
    "topic": {"subject_id", "code", "name"},
    "subtopic": {"topic_id", "code", "name"},
}


class AcademicRevalidationService:
    """Recheck selected academic records while their repository locks remain held."""

    def __init__(self, revalidation_repository: repository.AcademicRevalidationRepository):
        self.repository = revalidation_repository

    async def current_evidence(
        self, db: AsyncSession, *, target_kind: str, target_id: uuid.UUID, permitted_use: str, territory: str
    ):
        target_attributes = {"SYLLABUS": "syllabus_id"}
        if target_kind not in target_attributes:
            raise BadRequest("Invalid academic evidence scope.")
        evidence = await self.repository.current_evidence(
            db,
            target_kind=target_kind,
            target_id=target_id,
            permitted_use=permitted_use,
            territory=territory,
            now=utcnow(),
        )
        now = utcnow()
        if (
            evidence is None
            or evidence.status != "ATTESTED"
            or getattr(evidence, target_attributes[target_kind]) != target_id
            or evidence.permitted_use != permitted_use
            or evidence.territory != territory
            or not evidence.valid_from <= now < evidence.valid_until
        ):
            raise Conflict("No current attested evidence for this scope.", code="ACADEMIC_EVIDENCE_REQUIRED")
        return evidence


academic_revalidation_service = AcademicRevalidationService(repository.AcademicRevalidationRepository())


class AcademicEvidenceService:
    """Apply review policy while holding the evidence row lock."""

    def __init__(self, evidence_repository: repository.AcademicEvidenceRepository):
        self.repository = evidence_repository

    async def create(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        try:
            validated = AcademicEvidenceIn.model_validate(data)
        except ValidationError as exc:
            raise BadRequest("Invalid academic evidence.") from exc
        values = validated.model_dump()
        if not await self.repository.syllabus_exists(db, values["syllabus_id"]):
            raise NotFound("Academic evidence target not found.")
        return await self.repository.create(db, values, actor_id)

    async def transition(
        self, db: AsyncSession, evidence_id: uuid.UUID, actor_id: uuid.UUID, *, withdraw: bool, is_owner: bool = False
    ):
        """`is_owner`: the super admin may attest evidence they submitted; it is marked and audited."""
        item = await self.repository.lock(db, evidence_id)
        if item is None:
            raise NotFound("Academic evidence not found.")
        now = utcnow()
        if withdraw:
            if item.status != "ATTESTED":
                raise Conflict("Only attested evidence can be withdrawn.")
            item.status, item.withdrawn_by, item.withdrawn_at = "WITHDRAWN", actor_id, now
            action = "academic.evidence.withdrawn"
        else:
            if item.status != "DRAFT":
                raise Conflict("Only draft evidence can be attested.")
            own = item.created_by == actor_id
            if own and not is_owner:
                raise Forbidden("A different staff member must review the evidence.")
            if item.valid_until <= now:
                raise Conflict("Expired evidence cannot be attested.")
            item.status, item.reviewed_by, item.reviewed_at = "ATTESTED", actor_id, now
            item.owner_approved = own
            action = "academic.evidence.attested"
        return await self.repository.save_review(db, item, actor_id, action=action)


academic_evidence_service = AcademicEvidenceService(repository.AcademicEvidenceRepository())


class SyllabusService:
    """Validate syllabus changes against records locked for the transaction."""

    def __init__(self, syllabus_repository: repository.SyllabusRepository):
        self.repository = syllabus_repository

    async def create(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        if set(data) != {"examination_id", "subject_id", "version", "source_reference", "rights_reference"}:
            raise BadRequest("Invalid syllabus fields.")
        association = await self.repository.lock_association(db, data["examination_id"], data["subject_id"])
        if association is None:
            raise NotFound("Examination and subject association not found.")
        if association.status != "ACTIVE":
            raise Conflict("Examination and subject association is archived.")
        return await self.repository.create(db, data, actor_id)

    async def _draft_topic(
        self,
        db: AsyncSession,
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        actor_id: uuid.UUID,
        *,
        subtopic: bool,
    ):
        syllabus = await self.repository.lock_syllabus(db, syllabus_id)
        if syllabus is None:
            raise NotFound("Syllabus version not found.")
        if syllabus.status != "DRAFT":
            raise Conflict("Only draft syllabuses can be changed.")
        if syllabus.created_by != actor_id:
            raise Forbidden(
                "Only the draft author can change its subtopics."
                if subtopic
                else "Only the draft author can change its topics."
            )
        topic = await self.repository.lock_topic(db, topic_id)
        if topic is None or topic.subject_id != syllabus.subject_id:
            raise NotFound("Topic not found for this syllabus subject.")
        return syllabus, topic

    async def change_topic(
        self,
        db: AsyncSession,
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        actor_id: uuid.UUID,
        *,
        remove: bool,
    ):
        _, topic = await self._draft_topic(db, syllabus_id, topic_id, actor_id, subtopic=False)
        if not remove and topic.status != "ACTIVE":
            raise Conflict("Archived topics cannot be added.")
        if remove and await self.repository.has_subtopics(db, syllabus_id, topic_id):
            raise Conflict("Remove mapped subtopics before removing this topic.")
        await self.repository.write_topic(db, syllabus_id, topic_id, actor_id, remove=remove)

    async def change_subtopic(
        self,
        db: AsyncSession,
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        subtopic_id: uuid.UUID,
        actor_id: uuid.UUID,
        *,
        remove: bool,
    ):
        _, topic = await self._draft_topic(db, syllabus_id, topic_id, actor_id, subtopic=True)
        if await self.repository.mapped_topic(db, syllabus_id, topic_id) is None:
            raise NotFound("Topic is not mapped to this syllabus.")
        subtopic = await self.repository.lock_subtopic(db, subtopic_id)
        if subtopic is None or subtopic.topic_id != topic_id:
            raise NotFound("Subtopic not found for this topic.")
        if not remove and (topic.status != "ACTIVE" or subtopic.status != "ACTIVE"):
            raise Conflict("Archived topics or subtopics cannot be added.")
        await self.repository.write_subtopic(db, syllabus_id, topic_id, subtopic_id, actor_id, remove=remove)

    async def transition(
        self, db: AsyncSession, syllabus_id: uuid.UUID, actor_id: uuid.UUID, *, archive: bool, is_owner: bool = False
    ):
        """`is_owner`: the super admin may approve a syllabus they drafted; it is marked and audited."""
        syllabus = await self.repository.lock_syllabus(db, syllabus_id)
        if syllabus is None:
            raise NotFound("Syllabus version not found.")
        if archive:
            if syllabus.status != "APPROVED":
                raise Conflict("Only approved syllabuses can be archived.")
            syllabus.status = "ARCHIVED"
            action = "academic.syllabus.archived"
        else:
            if syllabus.status != "DRAFT":
                raise Conflict("Only draft syllabuses can be approved.")
            own = syllabus.created_by == actor_id
            if own and not is_owner:
                raise Forbidden("A different staff member must review the draft.")
            association = await self.repository.lock_association(
                db, syllabus.examination_id, syllabus.subject_id
            )
            if association is None or association.status != "ACTIVE":
                raise Conflict("Active examination and subject association is required for approval.")
            eligible = await self.repository.eligible(db, syllabus)
            topics = await self.repository.lock_topics(db, syllabus_id)
            if (
                not eligible
                or not topics
                or any(
                    topic.status != "ACTIVE" or topic.subject_id != syllabus.subject_id for topic in topics
                )
            ):
                raise Conflict("Active examination, subject and topics are required for approval.")
            subtopics = await self.repository.lock_subtopics(db, syllabus_id)
            if any(item.status != "ACTIVE" for item in subtopics):
                raise Conflict("All mapped subtopics must be active for approval.")
            await self.repository.write_snapshot(db, syllabus.id, topics, subtopics)
            syllabus.status, syllabus.reviewed_by, syllabus.reviewed_at = "APPROVED", actor_id, utcnow()
            syllabus.owner_approved = own
            action = "academic.syllabus.approved"
        return await self.repository.save_review(db, syllabus, actor_id, action=action)


syllabus_service = SyllabusService(repository.SyllabusRepository())


class AcademicService:
    """Academic catalogue operations with an injectable persistence boundary."""

    def __init__(self, academic_repository, revalidation: AcademicRevalidationService):
        self.repository = academic_repository
        self.revalidation = revalidation

    def _check_create(self, kind: str, data: dict[str, Any]) -> None:
        fields = set(data)
        optional = {"level_code"} if kind == "examination" else set()
        if (
            kind not in _CREATE_FIELDS
            or not _CREATE_FIELDS[kind] <= fields
            or fields - _CREATE_FIELDS[kind] - optional
        ):
            raise BadRequest("Invalid academic catalogue fields.")
        if "level_code" in data:
            self._check_level_code(data["level_code"])

    def _check_level_code(self, value: Any) -> None:
        if value is not None and (
            not isinstance(value, str)
            or len(value) > 40
            or re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", value) is None
        ):
            raise BadRequest("Invalid examination level code.")

    def _check_update(self, kind: str, data: dict[str, Any]) -> None:
        allowed = {"name", "status"} | ({"level_code"} if kind == "examination" else set())
        if (
            kind not in _MODELS
            or not data
            or not set(data) <= allowed
            or any(value is None for key, value in data.items() if key != "level_code")
            or ("status" in data and data["status"] not in {"ACTIVE", "ARCHIVED"})
        ):
            raise BadRequest("Invalid academic catalogue update.")
        if "level_code" in data:
            self._check_level_code(data["level_code"])

    def _check_status(self, status: str) -> None:
        if status not in {"ACTIVE", "ARCHIVED"}:
            raise BadRequest("Invalid academic catalogue status.")

    async def countries(self, db: AsyncSession, params: PageParams, *, active_only: bool) -> dict:
        return await self.repository.countries(db, params, active_only=active_only)

    async def academic_evidence_list(self, db: AsyncSession, params: PageParams) -> dict:
        return await self.repository.academic_evidence_list(db, params)

    async def lock_current_evidence(self, db: AsyncSession, scope: dict[str, Any]):
        """Lock an exact-scope attestation for the caller's transaction, or fail closed.

        This checks stored assertions only; callers must separately verify authority and rights.
        """
        try:
            validated = AcademicEvidenceScope.model_validate(scope)
        except ValidationError as exc:
            raise BadRequest("Invalid academic evidence scope.") from exc
        return await self.revalidation.current_evidence(db, **validated.model_dump())

    async def bodies(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, country_code: str | None
    ) -> dict:
        return await self.repository.bodies(db, params, active_only=active_only, country_code=country_code)

    async def associations(self, db: AsyncSession, params: PageParams, body_id: uuid.UUID) -> dict:
        if await self.repository.get_catalogue_reference(db, ExaminationBody, body_id) is None:
            raise NotFound("Examination body not found.")
        return await self.repository.associations(db, params, body_id)

    async def examinations(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, body_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.examinations(db, params, active_only=active_only, body_id=body_id)

    async def subjects(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, examination_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.subjects(
            db, params, active_only=active_only, examination_id=examination_id
        )

    async def examination_subjects(
        self, db: AsyncSession, params: PageParams, examination_id: uuid.UUID
    ) -> dict:
        if await self.repository.get_catalogue_reference(db, Examination, examination_id) is None:
            raise NotFound("Examination not found.")
        return await self.repository.examination_subjects(db, params, examination_id)

    async def check_subject_selection(
        self, db: AsyncSession, examination_id: uuid.UUID, subject_ids: list[uuid.UUID]
    ) -> dict:
        if not 1 <= len(subject_ids) <= 30 or len(set(subject_ids)) != len(subject_ids):
            raise BadRequest("Provide one to thirty distinct subjects.")
        examination = await self.repository.lock_examination_for_selection(db, examination_id)
        if examination is None:
            raise NotFound("Examination not found.")
        body = await self.repository.lock_body_for_selection(db, examination.body_id)
        if examination.status != "ACTIVE" or body is None or body.status != "ACTIVE":
            raise Conflict("An active examination and examination body are required.")
        associations = await self.repository.lock_selection_associations(db, examination_id, subject_ids)
        if len(associations) != len(subject_ids) or any(item.status != "ACTIVE" for item in associations):
            raise Conflict("Each subject must be active for this examination.")
        subjects = await self.repository.lock_selection_subjects(db, subject_ids)
        if len(subjects) != len(subject_ids) or any(item.status != "ACTIVE" for item in subjects):
            raise Conflict("Each selected subject must be active.")
        return {"examination_id": examination_id, "subject_ids": subject_ids}

    async def topics(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, subject_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.topics(db, params, active_only=active_only, subject_id=subject_id)

    async def subtopics(
        self, db: AsyncSession, params: PageParams, *, active_only: bool, topic_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.subtopics(db, params, active_only=active_only, topic_id=topic_id)

    async def create(self, db: AsyncSession, kind: str, data: dict[str, Any], actor_id: uuid.UUID):
        self._check_create(kind, data)
        references = {
            "examination": (ExaminationBody, "body_id", "Examination body not found."),
            "topic": (Subject, "subject_id", "Subject not found."),
            "subtopic": (Topic, "topic_id", "Topic not found."),
        }
        if kind in references:
            model, field, message = references[kind]
            if await self.repository.get_catalogue_reference(db, model, data[field]) is None:
                raise NotFound(message)
        return await self.repository.create(db, _MODELS[kind], data, actor_id)

    async def update(
        self, db: AsyncSession, kind: str, item_id: uuid.UUID, data: dict[str, Any], actor_id: uuid.UUID
    ):
        self._check_update(kind, data)
        model = _MODELS[kind]
        obj = await self.repository.lock_catalogue_reference(db, model, item_id)
        if obj is None:
            raise NotFound("Academic catalogue entry not found.")
        return await self.repository.update(db, model, obj, data, actor_id)

    async def set_association(
        self, db: AsyncSession, body_id: uuid.UUID, country_id: uuid.UUID, status: str, actor_id: uuid.UUID
    ):
        self._check_status(status)
        if (
            await self.repository.get_catalogue_reference(db, ExaminationBody, body_id) is None
            or await self.repository.get_catalogue_reference(db, Country, country_id) is None
        ):
            raise NotFound("Examination body or country not found.")
        return await self.repository.set_association(db, body_id, country_id, status, actor_id)

    async def set_examination_subject(
        self,
        db: AsyncSession,
        examination_id: uuid.UUID,
        subject_id: uuid.UUID,
        status: str,
        actor_id: uuid.UUID,
    ):
        self._check_status(status)
        if (
            await self.repository.get_catalogue_reference(db, Examination, examination_id) is None
            or await self.repository.get_catalogue_reference(db, Subject, subject_id) is None
        ):
            raise NotFound("Examination or subject not found.")
        return await self.repository.set_examination_subject(db, examination_id, subject_id, status, actor_id)

    async def syllabus_versions(
        self,
        db: AsyncSession,
        params: PageParams,
        examination_id: uuid.UUID | None,
        subject_id: uuid.UUID | None,
    ) -> dict:
        return await self.repository.syllabus_versions(db, params, examination_id, subject_id)

    async def syllabus_topics(self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID) -> dict:
        await self._require_syllabus(db, syllabus_id)
        return await self.repository.syllabus_topics(db, params, syllabus_id)

    async def _require_syllabus(self, db: AsyncSession, syllabus_id: uuid.UUID) -> None:
        if await self.repository.get_catalogue_reference(db, SyllabusVersion, syllabus_id) is None:
            raise NotFound("Syllabus version not found.")

    async def syllabus_snapshot(self, db: AsyncSession, syllabus_id: uuid.UUID):
        snapshot = await self.repository.syllabus_snapshot(db, syllabus_id)
        if snapshot is None:
            raise NotFound("Syllabus snapshot not found.")
        return snapshot

    async def syllabus_snapshot_topics(
        self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID
    ) -> dict:
        await self.syllabus_snapshot(db, syllabus_id)
        return await self.repository.syllabus_snapshot_topics(db, params, syllabus_id)

    async def syllabus_snapshot_subtopics(
        self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID, topic_id: uuid.UUID | None
    ) -> dict:
        await self.syllabus_snapshot(db, syllabus_id)
        return await self.repository.syllabus_snapshot_subtopics(db, params, syllabus_id, topic_id)

    async def syllabus_subtopics(
        self, db: AsyncSession, params: PageParams, syllabus_id: uuid.UUID, topic_id: uuid.UUID | None
    ) -> dict:
        await self._require_syllabus(db, syllabus_id)
        return await self.repository.syllabus_subtopics(db, params, syllabus_id, topic_id)

academic_service = AcademicService(repository.academic_repository, academic_revalidation_service)

# Backward-compatible bound methods for callers using the module API.
countries = academic_service.countries
academic_evidence_list = academic_service.academic_evidence_list
lock_current_evidence = academic_service.lock_current_evidence
bodies = academic_service.bodies
associations = academic_service.associations
examinations = academic_service.examinations
subjects = academic_service.subjects
examination_subjects = academic_service.examination_subjects
check_subject_selection = academic_service.check_subject_selection
topics = academic_service.topics
subtopics = academic_service.subtopics
create = academic_service.create
update = academic_service.update
set_association = academic_service.set_association
set_examination_subject = academic_service.set_examination_subject
syllabus_versions = academic_service.syllabus_versions
syllabus_topics = academic_service.syllabus_topics
syllabus_snapshot = academic_service.syllabus_snapshot
syllabus_snapshot_topics = academic_service.syllabus_snapshot_topics
syllabus_snapshot_subtopics = academic_service.syllabus_snapshot_subtopics
syllabus_subtopics = academic_service.syllabus_subtopics
