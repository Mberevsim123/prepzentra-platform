from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field, field_validator, model_validator

from app.core.schemas import ResponseModel, StrictModel

Status = Literal["ACTIVE", "ARCHIVED"]


class CountryIn(StrictModel):
    code: str = Field(pattern=r"^[A-Z]{2}$")
    name: str = Field(min_length=1, max_length=120)


class UpdateModel(StrictModel):
    @model_validator(mode="before")
    @classmethod
    def require_values(cls, data):
        if isinstance(data, dict) and (not data or any(value is None for value in data.values())):
            raise ValueError("Provide at least one non-null field.")
        return data


class CountryUpdate(UpdateModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    status: Status | None = None


class CountryOut(ResponseModel):
    id: uuid.UUID
    code: str
    name: str
    status: Status


class BodyIn(StrictModel):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")
    name: str = Field(min_length=1, max_length=200)


class BodyUpdate(UpdateModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Status | None = None


class BodyOut(ResponseModel):
    id: uuid.UUID
    code: str
    name: str
    status: Status


class AssociationIn(StrictModel):
    status: Status


class AssociationOut(ResponseModel):
    body_id: uuid.UUID
    country_id: uuid.UUID
    status: Status


class ExaminationIn(BodyIn):
    body_id: uuid.UUID
    level_code: str | None = Field(
        default=None, min_length=1, max_length=40, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$"
    )


class ExaminationUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Status | None = None
    level_code: str | None = Field(
        default=None, min_length=1, max_length=40, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$"
    )

    @model_validator(mode="before")
    @classmethod
    def require_values(cls, data):
        if isinstance(data, dict) and (
            not data or any(value is None for key, value in data.items() if key != "level_code")
        ):
            raise ValueError("Provide at least one field; only the level code may be null.")
        return data


class ExaminationOut(BodyOut):
    body_id: uuid.UUID


class AdminExaminationOut(ExaminationOut):
    level_code: str | None


class ExaminationSubjectOut(ResponseModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    status: Status


class SubjectSelectionCheckIn(StrictModel):
    subject_ids: list[uuid.UUID] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def require_distinct_subjects(self):
        if len(set(self.subject_ids)) != len(self.subject_ids):
            raise ValueError("Subjects must be distinct.")
        return self


class SubjectSelectionCheckOut(ResponseModel):
    examination_id: uuid.UUID
    subject_ids: list[uuid.UUID]


class TopicIn(BodyIn):
    subject_id: uuid.UUID


class TopicOut(BodyOut):
    subject_id: uuid.UUID


class SubtopicIn(BodyIn):
    topic_id: uuid.UUID


class SubtopicOut(BodyOut):
    topic_id: uuid.UUID


class SyllabusIn(StrictModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    version: str = Field(min_length=1, max_length=80)
    source_reference: str = Field(min_length=1, max_length=500)
    rights_reference: str = Field(min_length=1, max_length=240)


class SyllabusOut(ResponseModel):
    id: uuid.UUID
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    version: str
    source_reference: str
    rights_reference: str
    status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None


class SyllabusTopicOut(ResponseModel):
    syllabus_id: uuid.UUID
    topic_id: uuid.UUID


class SyllabusSubtopicOut(ResponseModel):
    syllabus_id: uuid.UUID
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID


class SyllabusSnapshotOut(ResponseModel):
    syllabus_id: uuid.UUID
    schema_version: int
    created_at: datetime


class SyllabusSnapshotTopicOut(ResponseModel):
    syllabus_id: uuid.UUID
    topic_id: uuid.UUID
    code: str
    name: str


class SyllabusSnapshotSubtopicOut(ResponseModel):
    syllabus_id: uuid.UUID
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID
    code: str
    name: str


class AcademicInstitutionIn(BodyIn):
    country_id: uuid.UUID
    marketplace_institution_id: uuid.UUID | None = None
    source_reference: str = Field(min_length=1, max_length=500)


class AcademicInstitutionUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    source_reference: str | None = Field(default=None, min_length=1, max_length=500)
    status: Status | None = None
    marketplace_institution_id: uuid.UUID | None = None

    @model_validator(mode="before")
    @classmethod
    def require_values(cls, data):
        if isinstance(data, dict) and (
            not data
            or any(value is None for key, value in data.items() if key != "marketplace_institution_id")
        ):
            raise ValueError("Provide at least one field; only the marketplace link may be null.")
        return data


class AcademicInstitutionOut(BodyOut):
    country_id: uuid.UUID
    marketplace_institution_id: uuid.UUID | None
    source_reference: str


class AcademicUnitIn(BodyIn):
    institution_id: uuid.UUID
    unit_type: str = Field(min_length=1, max_length=80)
    source_reference: str = Field(min_length=1, max_length=500)


class AcademicUnitUpdate(UpdateModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    unit_type: str | None = Field(default=None, min_length=1, max_length=80)
    source_reference: str | None = Field(default=None, min_length=1, max_length=500)
    status: Status | None = None


class AcademicUnitOut(BodyOut):
    institution_id: uuid.UUID
    unit_type: str
    source_reference: str


class AcademicProgrammeIn(BodyIn):
    source_reference: str = Field(min_length=1, max_length=500)


class AcademicProgrammeUpdate(UpdateModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    source_reference: str | None = Field(default=None, min_length=1, max_length=500)
    status: Status | None = None


class AcademicProgrammeOut(BodyOut):
    source_reference: str


class ProgrammeOfferingIn(BodyIn):
    institution_id: uuid.UUID
    programme_id: uuid.UUID
    unit_id: uuid.UUID | None = None
    source_reference: str = Field(min_length=1, max_length=500)


class ProgrammeOfferingUpdate(AcademicProgrammeUpdate):
    pass


class ProgrammeOfferingOut(BodyOut):
    institution_id: uuid.UUID
    programme_id: uuid.UUID
    unit_id: uuid.UUID | None
    source_reference: str


class AdmissionRequirementIn(StrictModel):
    offering_id: uuid.UUID
    cycle: str = Field(min_length=1, max_length=80)
    entry_route: str = Field(min_length=1, max_length=80)
    version: str = Field(min_length=1, max_length=80)
    summary: str = Field(min_length=1, max_length=4000)
    source_reference: str = Field(min_length=1, max_length=500)
    rights_reference: str = Field(min_length=1, max_length=240)


class AdmissionRequirementOut(ResponseModel):
    id: uuid.UUID
    offering_id: uuid.UUID
    cycle: str
    entry_route: str
    version: str
    summary: str
    source_reference: str
    rights_reference: str
    status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    is_selected: bool
    selected_by: uuid.UUID | None
    selected_at: datetime | None


class RequirementSelectionCheckOut(ResponseModel):
    requirement_id: uuid.UUID
    evidence_id: uuid.UUID
    checked_at: datetime


class AdmissionRuleNode(StrictModel):
    kind: Literal[
        "ALL",
        "ANY",
        "AT_LEAST",
        "SUBJECT_GRADE",
        "QUALIFICATION",
        "MIN_SCORE",
        "MAX_SITTINGS",
        "MANUAL_REVIEW",
    ]
    children: list[AdmissionRuleNode] | None = Field(default=None, min_length=1, max_length=20)
    count: int | None = Field(default=None, strict=True, ge=0, le=10000)
    subject_id: uuid.UUID | None = None
    scheme: str | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$"
    )
    grade: str | None = Field(
        default=None, min_length=1, max_length=40, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$"
    )
    qualification: str | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$"
    )
    note: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_shape(self):
        fields = {
            "ALL": {"kind", "children"},
            "ANY": {"kind", "children"},
            "AT_LEAST": {"kind", "children", "count"},
            "SUBJECT_GRADE": {"kind", "subject_id", "scheme", "grade"},
            "QUALIFICATION": {"kind", "qualification"},
            "MIN_SCORE": {"kind", "scheme", "count"},
            "MAX_SITTINGS": {"kind", "scheme", "count"},
            "MANUAL_REVIEW": {"kind", "note"},
        }[self.kind]
        if self.model_fields_set != fields or any(getattr(self, name) is None for name in fields):
            raise ValueError("Rule fields do not match the node kind.")
        if self.kind == "AT_LEAST" and not 1 <= self.count <= len(self.children):
            raise ValueError("Selection count must fit the children.")
        if self.kind == "MAX_SITTINGS" and not 1 <= self.count <= 10:
            raise ValueError("Sitting count must be between one and ten.")
        return self


class AdmissionRuleSetIn(StrictModel):
    requirement_id: uuid.UUID
    version: str = Field(min_length=1, max_length=80)
    source_reference: str = Field(min_length=1, max_length=500)
    expression: AdmissionRuleNode

    @field_validator("expression", mode="before")
    @classmethod
    def bound_tree(cls, value):
        stack = [(value, 1)]
        count = 0
        while stack:
            node, depth = stack.pop()
            count += 1
            if count > 100 or depth > 8:
                raise ValueError("A rule tree may have at most 100 nodes and eight levels.")
            if isinstance(node, dict) and isinstance(node.get("children"), list):
                if len(node["children"]) > 20:
                    raise ValueError("A rule group may have at most 20 children.")
                stack.extend((child, depth + 1) for child in node["children"])
        return value


class AdmissionRuleSetOut(ResponseModel):
    id: uuid.UUID
    requirement_id: uuid.UUID
    version: str
    source_reference: str
    expression: AdmissionRuleNode
    status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    is_selected: bool
    selected_by: uuid.UUID | None
    selected_at: datetime | None


class AdmissionRuleSelectionCheckOut(ResponseModel):
    rule_set_id: uuid.UUID
    requirement_id: uuid.UUID
    evidence_id: uuid.UUID
    checked_at: datetime


class SubjectCombinationIn(StrictModel):
    requirement_id: uuid.UUID
    code: str = Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")
    required_subject_ids: list[uuid.UUID] = Field(max_length=20)
    optional_subject_ids: list[uuid.UUID] = Field(max_length=20)
    optional_count: int = Field(strict=True, ge=0, le=20)

    @model_validator(mode="after")
    def validate_subjects(self):
        subjects = self.required_subject_ids + self.optional_subject_ids
        if not subjects or len(subjects) > 20 or len(set(subjects)) != len(subjects):
            raise ValueError("Provide one to twenty distinct subjects across both groups.")
        if (not self.optional_subject_ids and self.optional_count != 0) or (
            self.optional_subject_ids and not 1 <= self.optional_count <= len(self.optional_subject_ids)
        ):
            raise ValueError(
                "Optional count must select at least one and no more than the optional subjects."
            )
        return self


class SubjectCombinationOut(ResponseModel):
    id: uuid.UUID
    requirement_id: uuid.UUID
    code: str
    required_subject_ids: list[uuid.UUID]
    optional_subject_ids: list[uuid.UUID]
    optional_count: int
    status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None


class CombinationSnapshotOut(ResponseModel):
    combination_id: uuid.UUID
    schema_version: int
    optional_count: int
    created_at: datetime


class CombinationSnapshotMemberOut(ResponseModel):
    combination_id: uuid.UUID
    subject_id: uuid.UUID
    role: Literal["REQUIRED", "OPTIONAL"]
    code: str
    name: str


class CombinationExaminationIn(StrictModel):
    combination_id: uuid.UUID
    examination_id: uuid.UUID
    version: str = Field(min_length=1, max_length=80)
    source_reference: str = Field(min_length=1, max_length=500)
    rights_reference: str = Field(min_length=1, max_length=240)


class CombinationExaminationOut(ResponseModel):
    id: uuid.UUID
    combination_id: uuid.UUID
    examination_id: uuid.UUID
    version: str
    source_reference: str
    rights_reference: str
    status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    is_selected: bool
    selected_by: uuid.UUID | None
    selected_at: datetime | None


class CombinationDependencyInspectionOut(ResponseModel):
    link_id: uuid.UUID
    link_status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    combination_status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    requirement_status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    offering_status: Status
    institution_status: Status
    institution_country_status: Status
    unit_status: Status | None
    programme_status: Status
    examination_status: Status
    body_status: Status
    body_in_institution_country_status: Status | None
    subject_count: int
    inactive_or_unlinked_subject_count: int
    combination_snapshot_present: bool


class CombinationRevalidationOut(ResponseModel):
    link_id: uuid.UUID
    requirement_id: uuid.UUID
    requirement_evidence_id: uuid.UUID
    link_evidence_id: uuid.UUID
    checked_at: datetime


class AcademicEvidenceIn(StrictModel):
    syllabus_id: uuid.UUID | None = None
    requirement_id: uuid.UUID | None = None
    combination_examination_id: uuid.UUID | None = None
    permitted_use: Literal["REFERENCE", "REPRODUCE", "DISTRIBUTE", "ADAPT", "AI_PROCESS"]
    rights_holder: str = Field(min_length=1, max_length=200)
    source_reference: str = Field(min_length=1, max_length=500)
    evidence_reference: str = Field(min_length=1, max_length=240)
    territory: str = Field(min_length=1, max_length=120)
    valid_from: AwareDatetime
    valid_until: AwareDatetime

    @model_validator(mode="after")
    def validate_evidence(self):
        if (
            sum(
                value is not None
                for value in (self.syllabus_id, self.requirement_id, self.combination_examination_id)
            )
            != 1
        ):
            raise ValueError("Specify exactly one academic record.")
        if self.valid_until <= self.valid_from:
            raise ValueError("The validity end must be after its start.")
        return self


class AcademicEvidenceOut(AcademicEvidenceIn):
    id: uuid.UUID
    status: Literal["DRAFT", "ATTESTED", "WITHDRAWN"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    withdrawn_by: uuid.UUID | None
    withdrawn_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True, "extra": "forbid"}


class AcademicEvidenceScope(StrictModel):
    target_kind: Literal["SYLLABUS", "REQUIREMENT", "COMBINATION_EXAMINATION"]
    target_id: uuid.UUID
    permitted_use: Literal["REFERENCE", "REPRODUCE", "DISTRIBUTE", "ADAPT", "AI_PROCESS"]
    territory: str = Field(min_length=1, max_length=120)
