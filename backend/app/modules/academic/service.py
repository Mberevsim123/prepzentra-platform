"""Academic catalogue policies and orchestration.

Persistence and transaction handling are isolated in the academic repository.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from enum import StrEnum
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
    AdmissionRuleNode,
    AdmissionRuleSetIn,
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


class RuleDecision(StrEnum):
    SATISFIED = "SATISFIED"
    NOT_SATISFIED = "NOT_SATISFIED"
    INDETERMINATE = "INDETERMINATE"


class AdmissionRuleEvaluator:
    """Combine trusted leaf decisions; this does not establish admission eligibility.

    No production fact resolver is supplied. Callers must independently validate
    the rule's scope, evidence, rights and academic interpretation before use.
    """

    def __init__(self, resolve: Callable[[AdmissionRuleNode], RuleDecision] | None = None):
        self._resolve = resolve

    def evaluate(self, rule_set: AdmissionRuleSetIn) -> RuleDecision:
        # Revalidate even constructed or mutated models, including tree limits.
        validated = AdmissionRuleSetIn.model_validate(rule_set.model_dump(exclude_unset=True))
        return self._evaluate(validated.expression)

    def _evaluate(self, node: AdmissionRuleNode) -> RuleDecision:
        if node.kind == "MANUAL_REVIEW":
            return RuleDecision.INDETERMINATE
        if node.children is None:
            if self._resolve is None:
                return RuleDecision.INDETERMINATE
            result = self._resolve(node)
            if not isinstance(result, RuleDecision):
                raise ValueError("The rule resolver must return a RuleDecision.")
            return result

        decisions = [self._evaluate(child) for child in node.children]
        satisfied = decisions.count(RuleDecision.SATISFIED)
        unknown = decisions.count(RuleDecision.INDETERMINATE)
        if node.kind == "ALL":
            required = len(decisions)
        elif node.kind == "ANY":
            required = 1
        else:
            # Counting overlapping conditions as distinct can double-count a fact.
            seen: set[tuple] = set()
            for child in node.children:
                facts = self._fact_keys(child)
                if seen.intersection(facts):
                    return RuleDecision.INDETERMINATE
                seen.update(facts)
            required = node.count
        if satisfied >= required:
            return RuleDecision.SATISFIED
        if satisfied + unknown < required:
            return RuleDecision.NOT_SATISFIED
        return RuleDecision.INDETERMINATE

    def _fact_keys(self, node: AdmissionRuleNode) -> set[tuple]:
        if node.children is not None:
            return {key for child in node.children for key in self._fact_keys(child)}
        if node.kind == "SUBJECT_GRADE":
            return {(node.kind, node.subject_id, node.scheme)}
        if node.kind == "QUALIFICATION":
            return {(node.kind, node.qualification)}
        if node.kind in {"MIN_SCORE", "MAX_SITTINGS"}:
            return {(node.kind, node.scheme)}
        return {(node.kind,)}


class AcademicRevalidationService:
    """Recheck selected academic records while their repository locks remain held."""

    def __init__(self, revalidation_repository: repository.AcademicRevalidationRepository):
        self.repository = revalidation_repository

    async def current_evidence(
        self, db: AsyncSession, *, target_kind: str, target_id: uuid.UUID, permitted_use: str, territory: str
    ):
        target_attributes = {
            "SYLLABUS": "syllabus_id",
            "REQUIREMENT": "requirement_id",
            "COMBINATION_EXAMINATION": "combination_examination_id",
        }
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

    async def requirement_context(self, db: AsyncSession, requirement):
        offering = await self.repository.offering(db, requirement.offering_id)
        if offering is None or offering.status != "ACTIVE":
            raise Conflict("An active programme offering is required.")
        institution = await self.repository.institution(db, offering.institution_id)
        programme = await self.repository.programme(db, offering.programme_id)
        unit = await self.repository.unit(db, offering.unit_id) if offering.unit_id else None
        if (
            institution is None
            or institution.status != "ACTIVE"
            or programme is None
            or programme.status != "ACTIVE"
            or (offering.unit_id is not None and (unit is None or unit.status != "ACTIVE"))
        ):
            raise Conflict("Active institution, programme and academic unit are required.")
        country = await self.repository.country(db, institution.country_id)
        if country is None or country.status != "ACTIVE":
            raise Conflict("An active institution country is required.")
        evidence = await self.current_evidence(
            db,
            target_kind="REQUIREMENT",
            target_id=requirement.id,
            permitted_use="REFERENCE",
            territory=country.code,
        )
        if evidence.valid_until <= utcnow():
            raise Conflict("Current evidence has expired.", code="ACADEMIC_EVIDENCE_REQUIRED")
        return evidence

    async def selected_requirement(self, db: AsyncSession, requirement_id: uuid.UUID):
        requirement = await self.repository.requirement(db, requirement_id)
        if requirement is None:
            raise NotFound("Admission requirement not found.")
        if requirement.status != "APPROVED" or not requirement.is_selected:
            raise Conflict("An approved, selected admission requirement is required.")
        evidence = await self.requirement_context(db, requirement)
        checked_at = utcnow()
        if not evidence.valid_from <= checked_at < evidence.valid_until:
            raise Conflict("Current evidence has expired.", code="ACADEMIC_EVIDENCE_REQUIRED")
        return requirement, evidence, checked_at

    async def validate_combination(
        self, db: AsyncSession, combination_id: uuid.UUID, examination_id: uuid.UUID
    ):
        combination = await self.repository.combination(db, combination_id)
        if combination is None:
            raise NotFound("Subject combination not found.")
        if combination.status != "APPROVED":
            raise Conflict("An approved subject combination is required.")
        requirement = await self.repository.requirement(db, combination.requirement_id)
        if requirement is None or requirement.status != "APPROVED":
            raise Conflict("An approved admission requirement is required.")
        examination = await self.repository.examination(db, examination_id)
        if examination is None:
            raise NotFound("Examination not found.")
        if examination.status != "ACTIVE":
            raise Conflict("An active examination is required.")
        members = await self.repository.members(db, combination.id)
        required = sum(role == "REQUIRED" for _, role in members)
        optional = sum(role == "OPTIONAL" for _, role in members)
        if (
            not 1 <= len(members) <= 20
            or required + optional != len(members)
            or (optional == 0 and combination.optional_count != 0)
            or (optional > 0 and not 1 <= combination.optional_count <= optional)
        ):
            raise Conflict("Subject combination membership is invalid.")
        ids = [subject_id for subject_id, _ in members]
        associations = await self.repository.associations(db, examination.id, ids)
        if len(associations) != len(ids) or any(item.status != "ACTIVE" for item in associations):
            raise Conflict("All combination subjects must be active for this examination.")
        subjects = await self.repository.subjects(db, ids)
        if len(subjects) != len(ids):
            raise NotFound("One or more academic subjects were not found.")
        if any(subject.status != "ACTIVE" for subject in subjects):
            raise Conflict("All subjects must be active.")
        return combination, examination, members

    async def current_combination(self, db: AsyncSession, link_id: uuid.UUID):
        link = await self.repository.link(db, link_id)
        if link is None:
            raise NotFound("Combination examination link not found.")
        if link.status != "APPROVED":
            raise Conflict("An approved examination link is required.")
        combination, examination, live = await self.validate_combination(
            db, link.combination_id, link.examination_id
        )
        requirement, requirement_evidence, _ = await self.selected_requirement(db, combination.requirement_id)
        country_id, country_code = await self.repository.offering_country(db, requirement.offering_id)
        body = await self.repository.body(db, examination.body_id)
        association = await self.repository.body_country(db, examination.body_id, country_id)
        if body is None or body.status != "ACTIVE" or association is None or association.status != "ACTIVE":
            raise Conflict("An active examination body and country association are required.")
        snapshot = await self.repository.snapshot(db, combination.id)
        if (
            snapshot is None
            or snapshot.schema_version != 1
            or snapshot.optional_count != combination.optional_count
        ):
            raise Conflict("A matching combination snapshot is required.")
        historical = await self.repository.snapshot_members(db, combination.id)
        if live != historical:
            raise Conflict("The combination snapshot does not match the current membership.")
        link_evidence = await self.current_evidence(
            db,
            target_kind="COMBINATION_EXAMINATION",
            target_id=link.id,
            permitted_use="REFERENCE",
            territory=country_code,
        )
        checked_at = utcnow()
        if any(not e.valid_from <= checked_at < e.valid_until for e in (requirement_evidence, link_evidence)):
            raise Conflict("Current evidence has expired.", code="ACADEMIC_EVIDENCE_REQUIRED")
        return {
            "link_id": link.id,
            "requirement_id": requirement.id,
            "requirement_evidence_id": requirement_evidence.id,
            "link_evidence_id": link_evidence.id,
            "checked_at": checked_at,
        }

    async def selected_combination(
        self,
        db: AsyncSession,
        link_id: uuid.UUID,
        *,
        offering_id: uuid.UUID,
        cycle: str,
        entry_route: str,
        examination_id: uuid.UUID,
    ):
        link = await self.repository.link(db, link_id)
        if link is None:
            raise NotFound("Combination examination link not found.")
        if not link.is_selected or link.examination_id != examination_id:
            raise Conflict("The selected examination link does not match the requested scope.")
        result = await self.current_combination(db, link_id)
        requirement = await self.repository.requirement(db, result["requirement_id"])
        if (
            requirement is None
            or requirement.offering_id != offering_id
            or requirement.cycle != cycle
            or requirement.entry_route != entry_route
        ):
            raise Conflict("The selected examination link does not match the requested scope.")
        evidence = await self.repository.evidences(
            db, (result["requirement_evidence_id"], result["link_evidence_id"])
        )
        now = utcnow()
        if len(evidence) != 2 or any(
            item.status != "ATTESTED" or not item.valid_from <= now < item.valid_until for item in evidence
        ):
            raise Conflict(
                "Current evidence has expired or been withdrawn.", code="ACADEMIC_EVIDENCE_REQUIRED"
            )
        return {**result, "checked_at": now}


academic_revalidation_service = AcademicRevalidationService(
    repository.AcademicRevalidationRepository(repository.academic_repository)
)


class AdmissionRuleSetService:
    """Review rule sets against locked requirements and subject records."""

    def __init__(
        self,
        rule_repository: repository.AdmissionRuleSetRepository,
        revalidation: AcademicRevalidationService,
    ):
        self.repository = rule_repository
        self.revalidation = revalidation

    async def create(self, db: AsyncSession, data: dict, actor_id: uuid.UUID):
        try:
            body = AdmissionRuleSetIn.model_validate(data)
        except ValidationError as exc:
            raise BadRequest("Invalid admission rule set.") from exc
        values = body.model_dump(mode="json", exclude_none=True)
        values["requirement_id"] = body.requirement_id
        requirement = await self.repository.lock_requirement(db, body.requirement_id)
        if requirement is None:
            raise NotFound("Admission requirement not found.")
        if requirement.status != "APPROVED":
            raise Conflict("An approved admission requirement is required.")
        await self._lock_subjects(db, self._subject_ids(values["expression"]))
        return await self.repository.create(db, values, actor_id)

    async def _lock_subjects(self, db: AsyncSession, subject_ids: list[uuid.UUID]):
        subjects = await self.repository.lock_subjects(db, subject_ids)
        if len(subjects) != len(subject_ids):
            raise NotFound("One or more academic subjects were not found.")
        if any(subject.status != "ACTIVE" for subject in subjects):
            raise Conflict("All subjects must be active.")

    @staticmethod
    def _subject_ids(expression: dict) -> list[uuid.UUID]:
        stack = [expression]
        ids: set[uuid.UUID] = set()
        while stack:
            node = stack.pop()
            if node["kind"] == "SUBJECT_GRADE":
                ids.add(uuid.UUID(node["subject_id"]))
            stack.extend(node.get("children", []))
        return sorted(ids)

    async def transition(self, db: AsyncSession, item_id: uuid.UUID, actor_id: uuid.UUID, *, archive: bool):
        item = await self.repository.lock(db, item_id)
        if item is None:
            raise NotFound("Admission rule set not found.")
        details = None
        if archive:
            if item.status != "APPROVED":
                raise Conflict("Only approved admission rule sets can be archived.")
            item.status = "ARCHIVED"
            item.is_selected, item.selected_by, item.selected_at = False, None, None
            action = "academic.admission_rule_set.archived"
        else:
            if item.status != "DRAFT":
                raise Conflict("Only draft admission rule sets can be approved.")
            if item.created_by == actor_id:
                raise Forbidden("A different staff member must review the rule set.")
            _, evidence, _ = await self.revalidation.selected_requirement(db, item.requirement_id)
            await self._lock_subjects(db, self._subject_ids(item.expression))
            now = utcnow()
            if not evidence.valid_from <= now < evidence.valid_until:
                raise Conflict("Current evidence has expired.", code="ACADEMIC_EVIDENCE_REQUIRED")
            item.status, item.reviewed_by, item.reviewed_at = "APPROVED", actor_id, now
            action = "academic.admission_rule_set.approved"
            details = {"requirement_evidence_id": str(evidence.id)}
        return await self.repository.save_review(db, item, actor_id, action=action, details=details)

    async def _current_dependencies(self, db: AsyncSession, item):
        requirement, evidence, _ = await self.revalidation.selected_requirement(db, item.requirement_id)
        await self._lock_subjects(db, self._subject_ids(item.expression))
        checked_at = utcnow()
        if not evidence.valid_from <= checked_at < evidence.valid_until:
            raise Conflict("Current evidence has expired.", code="ACADEMIC_EVIDENCE_REQUIRED")
        return requirement, evidence, checked_at

    async def select(self, db: AsyncSession, item_id: uuid.UUID, actor_id: uuid.UUID, *, clear: bool):
        item = await self.repository.lock(db, item_id)
        if item is None:
            raise NotFound("Admission rule set not found.")
        evidence_id = None
        if clear:
            if not item.is_selected:
                raise Conflict("This admission rule set is not selected.")
            item.is_selected, item.selected_by, item.selected_at = False, None, None
        else:
            if item.status != "APPROVED" or item.is_selected:
                raise Conflict("Select an approved, unselected admission rule set.")
            if item.created_by == actor_id:
                raise Forbidden("A different staff member must select the rule set.")
            _, evidence, now = await self._current_dependencies(db, item)
            evidence_id = evidence.id
            item.is_selected, item.selected_by, item.selected_at = True, actor_id, now
        return await self.repository.save_selection(db, item, actor_id, clear=clear, evidence_id=evidence_id)

    async def check_selection(self, db: AsyncSession, item_id: uuid.UUID):
        item = await self.repository.lock(db, item_id)
        if item is None:
            raise NotFound("Admission rule set not found.")
        if item.status != "APPROVED" or not item.is_selected:
            raise Conflict("An approved, selected admission rule set is required.")
        requirement, evidence, checked_at = await self._current_dependencies(db, item)
        return {
            "rule_set_id": item.id,
            "requirement_id": requirement.id,
            "evidence_id": evidence.id,
            "checked_at": checked_at,
        }


admission_rule_set_service = AdmissionRuleSetService(
    repository.AdmissionRuleSetRepository(repository.academic_repository), academic_revalidation_service
)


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
        for field in ("syllabus_id", "requirement_id", "combination_examination_id"):
            target_id = values[field]
            if target_id is not None and not await self.repository.target_exists(db, field, target_id):
                raise NotFound("Academic evidence target not found.")
        return await self.repository.create(db, values, actor_id)

    async def transition(
        self, db: AsyncSession, evidence_id: uuid.UUID, actor_id: uuid.UUID, *, withdraw: bool
    ):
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
            if item.created_by == actor_id:
                raise Forbidden("A different staff member must review the evidence.")
            if item.valid_until <= now:
                raise Conflict("Expired evidence cannot be attested.")
            item.status, item.reviewed_by, item.reviewed_at = "ATTESTED", actor_id, now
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
        self, db: AsyncSession, syllabus_id: uuid.UUID, actor_id: uuid.UUID, *, archive: bool
    ):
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
            if syllabus.created_by == actor_id:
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
            action = "academic.syllabus.approved"
        return await self.repository.save_review(db, syllabus, actor_id, action=action)


syllabus_service = SyllabusService(repository.SyllabusRepository())


class AdmissionRequirementService:
    """Apply approval policy while holding the requirement and offering locks."""

    def __init__(self, requirement_repository: repository.AdmissionRequirementRepository):
        self.repository = requirement_repository

    async def transition(
        self, db: AsyncSession, requirement_id: uuid.UUID, actor_id: uuid.UUID, *, archive: bool
    ):
        requirement = await self.repository.lock(db, requirement_id)
        if requirement is None:
            raise NotFound("Admission requirement not found.")
        if archive:
            if requirement.status != "APPROVED":
                raise Conflict("Only approved admission requirements can be archived.")
            requirement.status = "ARCHIVED"
            requirement.is_selected = False
            requirement.selected_by = None
            requirement.selected_at = None
            action = "academic.admission_requirement.archived"
        else:
            if requirement.status != "DRAFT":
                raise Conflict("Only draft admission requirements can be approved.")
            if requirement.created_by == actor_id:
                raise Forbidden("A different staff member must review the draft.")
            offering = await self.repository.lock_offering(db, requirement.offering_id)
            if offering is None or offering.status != "ACTIVE":
                raise Conflict("An active programme offering is required for approval.")
            requirement.status, requirement.reviewed_by, requirement.reviewed_at = (
                "APPROVED",
                actor_id,
                utcnow(),
            )
            action = "academic.admission_requirement.approved"
        return await self.repository.save_review(db, requirement, actor_id, action=action)


admission_requirement_service = AdmissionRequirementService(repository.AdmissionRequirementRepository())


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

    async def admission_rule_sets(
        self, db: AsyncSession, params: PageParams, requirement_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.admission_rule_sets(db, params, requirement_id)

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

    async def academic_institutions(
        self, db: AsyncSession, params: PageParams, country_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.academic_institutions(db, params, country_id)

    async def create_academic_institution(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        if set(data) != {"country_id", "marketplace_institution_id", "code", "name", "source_reference"}:
            raise BadRequest("Invalid academic institution fields.")
        country = await self.repository.lock_country(db, data["country_id"])
        if country is None:
            raise NotFound("Country not found.")
        if country.status != "ACTIVE":
            raise Conflict("Country is archived.")
        marketplace_id = data["marketplace_institution_id"]
        if (
            marketplace_id is not None
            and await self.repository.lock_marketplace_institution(db, marketplace_id) is None
        ):
            raise NotFound("Marketplace institution not found.")
        return await self.repository.create_academic_institution(db, data, actor_id)

    async def update_academic_institution(
        self, db: AsyncSession, institution_id: uuid.UUID, data: dict[str, Any], actor_id: uuid.UUID
    ):
        if (
            not data
            or not set(data) <= {"name", "source_reference", "status", "marketplace_institution_id"}
            or any(value is None for key, value in data.items() if key != "marketplace_institution_id")
            or ("status" in data and data["status"] not in {"ACTIVE", "ARCHIVED"})
        ):
            raise BadRequest("Invalid academic institution update.")
        marketplace_id = data.get("marketplace_institution_id")
        # Lock the marketplace record first to match its delete path.
        if (
            marketplace_id is not None
            and await self.repository.lock_marketplace_institution(db, marketplace_id) is None
        ):
            raise NotFound("Marketplace institution not found.")
        institution = await self.repository.lock_institution(db, institution_id)
        if institution is None:
            raise NotFound("Academic institution not found.")
        return await self.repository.update_academic_institution(db, institution, data, actor_id)

    async def academic_units(
        self, db: AsyncSession, params: PageParams, institution_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.academic_units(db, params, institution_id)

    async def create_academic_unit(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        if set(data) != {"institution_id", "code", "name", "unit_type", "source_reference"}:
            raise BadRequest("Invalid academic unit fields.")
        institution = await self.repository.lock_institution(db, data["institution_id"])
        if institution is None:
            raise NotFound("Academic institution not found.")
        if institution.status != "ACTIVE":
            raise Conflict("Academic institution is archived.")
        return await self.repository.create_academic_unit(db, data, actor_id)

    async def update_academic_unit(
        self, db: AsyncSession, unit_id: uuid.UUID, data: dict[str, Any], actor_id: uuid.UUID
    ):
        if (
            not data
            or not set(data) <= {"name", "unit_type", "source_reference", "status"}
            or any(value is None for value in data.values())
            or ("status" in data and data["status"] not in {"ACTIVE", "ARCHIVED"})
        ):
            raise BadRequest("Invalid academic unit update.")
        unit = await self.repository.lock_unit(db, unit_id)
        if unit is None:
            raise NotFound("Academic unit not found.")
        return await self.repository.update_academic_unit(db, unit, data, actor_id)

    async def academic_programmes(self, db: AsyncSession, params: PageParams) -> dict:
        return await self.repository.academic_programmes(db, params)

    async def create_academic_programme(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        if set(data) != {"code", "name", "source_reference"}:
            raise BadRequest("Invalid academic programme fields.")
        return await self.repository.create_academic_programme(db, data, actor_id)

    async def update_academic_programme(
        self, db: AsyncSession, programme_id: uuid.UUID, data: dict[str, Any], actor_id: uuid.UUID
    ):
        if (
            not data
            or not set(data) <= {"name", "source_reference", "status"}
            or any(value is None for value in data.values())
            or ("status" in data and data["status"] not in {"ACTIVE", "ARCHIVED"})
        ):
            raise BadRequest("Invalid academic programme update.")
        programme = await self.repository.lock_programme(db, programme_id)
        if programme is None:
            raise NotFound("Academic programme not found.")
        return await self.repository.update_academic_programme(db, programme, data, actor_id)

    async def programme_offerings(
        self,
        db: AsyncSession,
        params: PageParams,
        institution_id: uuid.UUID | None,
        programme_id: uuid.UUID | None,
    ) -> dict:
        return await self.repository.programme_offerings(db, params, institution_id, programme_id)

    async def create_programme_offering(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        if set(data) != {"institution_id", "programme_id", "unit_id", "code", "name", "source_reference"}:
            raise BadRequest("Invalid academic programme offering fields.")
        # Match the existing parent lock order so archival cannot race creation.
        institution = await self.repository.lock_institution(db, data["institution_id"])
        programme = await self.repository.lock_programme(db, data["programme_id"])
        if institution is None or programme is None:
            raise NotFound("Academic institution or programme not found.")
        if institution.status != "ACTIVE" or programme.status != "ACTIVE":
            raise Conflict("Academic institution and programme must be active.")
        if data["unit_id"] is not None:
            unit = await self.repository.lock_unit(db, data["unit_id"])
            if unit is None or unit.institution_id != institution.id:
                raise NotFound("Academic unit not found for this institution.")
            if unit.status != "ACTIVE":
                raise Conflict("Academic unit must be active.")
        return await self.repository.create_programme_offering(db, data, actor_id)

    async def update_programme_offering(
        self, db: AsyncSession, offering_id: uuid.UUID, data: dict[str, Any], actor_id: uuid.UUID
    ):
        if (
            not data
            or not set(data) <= {"name", "source_reference", "status"}
            or any(value is None for value in data.values())
            or ("status" in data and data["status"] not in {"ACTIVE", "ARCHIVED"})
        ):
            raise BadRequest("Invalid academic programme offering update.")
        offering = await self.repository.lock_offering(db, offering_id)
        if offering is None:
            raise NotFound("Academic programme offering not found.")
        return await self.repository.update_programme_offering(db, offering, data, actor_id)

    async def admission_requirements(
        self, db: AsyncSession, params: PageParams, offering_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.admission_requirements(db, params, offering_id)

    async def check_requirement_selection(self, db: AsyncSession, requirement_id: uuid.UUID) -> dict:
        requirement, evidence, checked_at = await self.revalidation.selected_requirement(db, requirement_id)
        return {"requirement_id": requirement.id, "evidence_id": evidence.id, "checked_at": checked_at}

    async def select_admission_requirement(
        self, db: AsyncSession, requirement_id: uuid.UUID, actor_id: uuid.UUID, *, clear: bool
    ):
        requirement = await self.repository.lock_requirement(db, requirement_id)
        if requirement is None:
            raise NotFound("Admission requirement not found.")
        evidence_id = None
        if clear:
            if not requirement.is_selected:
                raise Conflict("This admission requirement is not selected.")
            requirement.is_selected, requirement.selected_by, requirement.selected_at = False, None, None
        else:
            if requirement.status != "APPROVED" or requirement.is_selected:
                raise Conflict("Select an approved, unselected admission requirement.")
            if requirement.created_by == actor_id:
                raise Forbidden("A different staff member must select the requirement.")
            evidence = await self.revalidation.requirement_context(db, requirement)
            evidence_id = evidence.id
            requirement.is_selected, requirement.selected_by, requirement.selected_at = (
                True,
                actor_id,
                utcnow(),
            )
        return await self.repository.save_requirement_selection(
            db, requirement, actor_id, clear=clear, evidence_id=evidence_id
        )

    async def create_admission_requirement(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        if set(data) != {
            "offering_id",
            "cycle",
            "entry_route",
            "version",
            "summary",
            "source_reference",
            "rights_reference",
        }:
            raise BadRequest("Invalid admission requirement fields.")
        offering = await self.repository.lock_offering(db, data["offering_id"])
        if offering is None:
            raise NotFound("Academic programme offering not found.")
        if offering.status != "ACTIVE":
            raise Conflict("Academic programme offering must be active.")
        return await self.repository.create_admission_requirement(db, data, actor_id)

    async def subject_combinations(
        self, db: AsyncSession, params: PageParams, requirement_id: uuid.UUID | None
    ) -> dict:
        return await self.repository.subject_combinations(db, params, requirement_id)

    async def create_subject_combination(self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID):
        if set(data) != {
            "requirement_id",
            "code",
            "required_subject_ids",
            "optional_subject_ids",
            "optional_count",
        }:
            raise BadRequest("Invalid subject combination fields.")
        required, optional, count = (
            data["required_subject_ids"],
            data["optional_subject_ids"],
            data["optional_count"],
        )
        if (
            not isinstance(required, list)
            or not isinstance(optional, list)
            or type(count) is not int
            or not all(isinstance(subject_id, uuid.UUID) for subject_id in required + optional)
        ):
            raise BadRequest("Invalid subject combination members.")
        subjects = required + optional
        if (
            not 1 <= len(subjects) <= 20
            or len(set(subjects)) != len(subjects)
            or (not optional and count != 0)
            or (optional and not 1 <= count <= len(optional))
        ):
            raise BadRequest("Invalid subject combination members.")
        requirement = await self.repository.lock_requirement(db, data["requirement_id"])
        if requirement is None:
            raise NotFound("Admission requirement not found.")
        if requirement.status != "APPROVED":
            raise Conflict("An approved admission requirement is required.")
        await self._lock_active_subjects(db, subjects)
        return await self.repository.create_subject_combination(db, data, actor_id)

    async def _lock_active_subjects(self, db: AsyncSession, subject_ids: list[uuid.UUID]):
        subjects = await self.repository.lock_subjects(db, subject_ids)
        if len(subjects) != len(subject_ids):
            raise NotFound("One or more academic subjects were not found.")
        if any(subject.status != "ACTIVE" for subject in subjects):
            raise Conflict("All subjects must be active.")
        return subjects

    async def transition_subject_combination(
        self, db: AsyncSession, combination_id: uuid.UUID, actor_id: uuid.UUID, *, archive: bool
    ):
        combination = await self.repository.lock_subject_combination(db, combination_id)
        if combination is None:
            raise NotFound("Subject combination not found.")
        if archive:
            if combination.status != "APPROVED":
                raise Conflict("Only approved subject combinations can be archived.")
            combination.status = "ARCHIVED"
        else:
            if combination.status != "DRAFT":
                raise Conflict("Only draft subject combinations can be approved.")
            if combination.created_by == actor_id:
                raise Forbidden("A different staff member must review the draft.")
            requirement = await self.repository.lock_requirement(db, combination.requirement_id)
            if requirement is None or requirement.status != "APPROVED":
                raise Conflict("An approved admission requirement is required.")
            members = await self.repository.combination_members(db, combination.id)
            required = sum(role == "REQUIRED" for _, role in members)
            optional = sum(role == "OPTIONAL" for _, role in members)
            if (
                not 1 <= len(members) <= 20
                or (optional == 0 and combination.optional_count != 0)
                or (optional > 0 and not 1 <= combination.optional_count <= optional)
                or required + optional != len(members)
            ):
                raise Conflict("Subject combination membership is invalid.")
            subjects = await self._lock_active_subjects(db, [subject_id for subject_id, _ in members])
            await self.repository.create_combination_snapshot(db, combination, members, subjects)
            combination.status, combination.reviewed_by, combination.reviewed_at = (
                "APPROVED",
                actor_id,
                utcnow(),
            )
        return await self.repository.save_subject_combination_review(
            db, combination, actor_id, archive=archive
        )

    async def combination_snapshot(self, db: AsyncSession, combination_id: uuid.UUID):
        snapshot = await self.repository.combination_snapshot(db, combination_id)
        if snapshot is None:
            raise NotFound("Subject combination snapshot not found.")
        return snapshot

    async def combination_snapshot_members(
        self, db: AsyncSession, params: PageParams, combination_id: uuid.UUID
    ) -> dict:
        await self.combination_snapshot(db, combination_id)
        return await self.repository.combination_snapshot_members(db, params, combination_id)

    async def combination_examinations(
        self,
        db: AsyncSession,
        params: PageParams,
        combination_id: uuid.UUID | None,
        examination_id: uuid.UUID | None,
    ) -> dict:
        return await self.repository.combination_examinations(db, params, combination_id, examination_id)

    async def combination_dependency_inspection(self, db: AsyncSession, link_id: uuid.UUID) -> dict:
        result = await self.repository.combination_dependency_inspection(db, link_id)
        if result is None:
            raise NotFound("Combination examination link not found.")
        return result

    async def check_combination_examination(self, db: AsyncSession, link_id: uuid.UUID) -> dict:
        return await self.revalidation.current_combination(db, link_id)

    async def check_selected_combination_scope(
        self,
        db: AsyncSession,
        link_id: uuid.UUID,
        *,
        offering_id: uuid.UUID,
        cycle: str,
        entry_route: str,
        examination_id: uuid.UUID,
    ) -> dict:
        return await self.revalidation.selected_combination(
            db,
            link_id,
            offering_id=offering_id,
            cycle=cycle,
            entry_route=entry_route,
            examination_id=examination_id,
        )

    async def select_combination_examination(
        self, db: AsyncSession, link_id: uuid.UUID, actor_id: uuid.UUID, *, clear: bool
    ):
        link = await self.repository.lock_combination_for_selection(db, link_id)
        if link is None:
            raise NotFound("Combination examination link not found.")
        details = None
        if clear:
            if not link.is_selected:
                raise Conflict("This examination link is not selected.")
            link.is_selected, link.selected_by, link.selected_at = False, None, None
        else:
            if link.status != "APPROVED" or link.is_selected:
                raise Conflict("Select an approved, unselected examination link.")
            if link.created_by == actor_id:
                raise Forbidden("A different staff member must select the examination link.")
            checked = await self.revalidation.current_combination(db, link_id)
            evidence_ids = (checked["requirement_evidence_id"], checked["link_evidence_id"])
            evidence = await self.repository.lock_evidence_records(db, evidence_ids)
            now = utcnow()
            if len(evidence) != 2 or any(
                item.status != "ATTESTED" or not item.valid_from <= now < item.valid_until
                for item in evidence
            ):
                raise Conflict(
                    "Current evidence has expired or been withdrawn.", code="ACADEMIC_EVIDENCE_REQUIRED"
                )
            link.is_selected, link.selected_by, link.selected_at = True, actor_id, now
            details = {
                "requirement_evidence_id": str(evidence_ids[0]),
                "link_evidence_id": str(evidence_ids[1]),
            }
        return await self.repository.save_combination_selection(
            db, link, actor_id, clear=clear, details=details
        )

    async def create_combination_examination(
        self, db: AsyncSession, data: dict[str, Any], actor_id: uuid.UUID
    ):
        if set(data) != {
            "combination_id",
            "examination_id",
            "version",
            "source_reference",
            "rights_reference",
        }:
            raise BadRequest("Invalid combination examination fields.")
        await self.revalidation.validate_combination(db, data["combination_id"], data["examination_id"])
        return await self.repository.create_combination_examination(db, data, actor_id)

    async def transition_combination_examination(
        self, db: AsyncSession, link_id: uuid.UUID, actor_id: uuid.UUID, *, archive: bool
    ):
        link = await self.repository.lock_combination_examination(db, link_id)
        if link is None:
            raise NotFound("Combination examination link not found.")
        if archive:
            if link.status != "APPROVED":
                raise Conflict("Only approved combination examination links can be archived.")
            link.status = "ARCHIVED"
            link.is_selected, link.selected_by, link.selected_at = False, None, None
        else:
            if link.status != "DRAFT":
                raise Conflict("Only draft combination examination links can be approved.")
            if link.created_by == actor_id:
                raise Forbidden("A different staff member must review the draft.")
            await self.revalidation.validate_combination(db, link.combination_id, link.examination_id)
            link.status, link.reviewed_by, link.reviewed_at = "APPROVED", actor_id, utcnow()
        return await self.repository.save_combination_examination_review(db, link, actor_id, archive=archive)


academic_service = AcademicService(repository.academic_repository, academic_revalidation_service)

# Backward-compatible bound methods for callers using the module API.
countries = academic_service.countries
academic_evidence_list = academic_service.academic_evidence_list
admission_rule_sets = academic_service.admission_rule_sets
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
academic_institutions = academic_service.academic_institutions
create_academic_institution = academic_service.create_academic_institution
update_academic_institution = academic_service.update_academic_institution
academic_units = academic_service.academic_units
create_academic_unit = academic_service.create_academic_unit
update_academic_unit = academic_service.update_academic_unit
academic_programmes = academic_service.academic_programmes
create_academic_programme = academic_service.create_academic_programme
update_academic_programme = academic_service.update_academic_programme
programme_offerings = academic_service.programme_offerings
create_programme_offering = academic_service.create_programme_offering
update_programme_offering = academic_service.update_programme_offering
admission_requirements = academic_service.admission_requirements
check_requirement_selection = academic_service.check_requirement_selection
select_admission_requirement = academic_service.select_admission_requirement
create_admission_requirement = academic_service.create_admission_requirement
subject_combinations = academic_service.subject_combinations
create_subject_combination = academic_service.create_subject_combination
transition_subject_combination = academic_service.transition_subject_combination
combination_snapshot = academic_service.combination_snapshot
combination_snapshot_members = academic_service.combination_snapshot_members
combination_examinations = academic_service.combination_examinations
combination_dependency_inspection = academic_service.combination_dependency_inspection
check_combination_examination = academic_service.check_combination_examination
check_selected_combination_scope = academic_service.check_selected_combination_scope
select_combination_examination = academic_service.select_combination_examination
create_combination_examination = academic_service.create_combination_examination
transition_combination_examination = academic_service.transition_combination_examination
