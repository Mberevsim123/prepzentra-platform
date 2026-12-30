from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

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
    owner_approved: bool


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


class AcademicEvidenceIn(StrictModel):
    syllabus_id: uuid.UUID
    permitted_use: Literal["REFERENCE", "REPRODUCE", "DISTRIBUTE", "ADAPT", "AI_PROCESS"]
    rights_holder: str = Field(min_length=1, max_length=200)
    source_reference: str = Field(min_length=1, max_length=500)
    evidence_reference: str = Field(min_length=1, max_length=240)
    territory: str = Field(min_length=1, max_length=120)
    valid_from: AwareDatetime
    valid_until: AwareDatetime

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.valid_until <= self.valid_from:
            raise ValueError("The validity end must be after its start.")
        return self


class AcademicEvidenceOut(AcademicEvidenceIn):
    id: uuid.UUID
    status: Literal["DRAFT", "ATTESTED", "WITHDRAWN"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    owner_approved: bool
    withdrawn_by: uuid.UUID | None
    withdrawn_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True, "extra": "forbid"}


class AcademicEvidenceScope(StrictModel):
    target_kind: Literal["SYLLABUS"]
    target_id: uuid.UUID
    permitted_use: Literal["REFERENCE", "REPRODUCE", "DISTRIBUTE", "ADAPT", "AI_PROCESS"]
    territory: str = Field(min_length=1, max_length=120)
