from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from app.core.schemas import ResponseModel, StrictModel
from app.modules.question_bank.models import OPEN_LICENCES, ORIGINAL_WORK, WRITTEN_PERMISSION

OptionLabel = Literal["A", "B", "C", "D", "E"]
Origin = Literal["PAST", "PRACTICE"]
QuestionStatus = Literal["DRAFT", "PUBLISHED", "WITHDRAWN"]
Licence = Literal[
    "CC0-1.0",
    "CC-BY-3.0",
    "CC-BY-4.0",
    "CC-BY-SA-3.0",
    "CC-BY-SA-4.0",
    "PUBLIC-DOMAIN",
    "WRITTEN-PERMISSION",
    "PREPZENTRA-ORIGINAL",
]


class PaperIn(StrictModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    year: int = Field(ge=1950, le=2100)
    sitting: str = Field(default="MAIN", max_length=40, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")


class PaperStatusIn(StrictModel):
    status: Literal["ACTIVE", "ARCHIVED"]


class PaperOut(ResponseModel):
    id: uuid.UUID
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    year: int
    sitting: str
    status: Literal["ACTIVE", "ARCHIVED"]


class SourceIn(StrictModel):
    title: str = Field(min_length=1, max_length=240)
    rights_holder: str = Field(min_length=1, max_length=200)
    licence: Licence
    source_url: str | None = Field(default=None, max_length=500, pattern=r"^https?://\S+$")
    attribution: str | None = Field(default=None, min_length=1, max_length=500)
    evidence_reference: str | None = Field(default=None, min_length=1, max_length=240)
    valid_until: AwareDatetime | None = None

    @model_validator(mode="after")
    def licence_evidence(self):
        if self.licence in OPEN_LICENCES and not (self.source_url and self.attribution):
            raise ValueError("An open licence needs a source URL and an attribution line.")
        if self.licence == WRITTEN_PERMISSION and not self.evidence_reference:
            raise ValueError("Written permission needs a reference to where it is filed.")
        if self.licence != WRITTEN_PERMISSION and self.valid_until:
            raise ValueError("Only written permission can expire.")
        if self.licence == ORIGINAL_WORK and self.source_url:
            raise ValueError("Original work has no source URL.")
        return self


class SourceOut(ResponseModel):
    id: uuid.UUID
    title: str
    rights_holder: str
    licence: Licence
    source_url: str | None
    attribution: str | None
    evidence_reference: str | None
    valid_until: datetime | None
    status: Literal["DRAFT", "APPROVED", "WITHDRAWN"]
    created_by: uuid.UUID
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    owner_approved: bool


class VersionIn(StrictModel):
    passage: str | None = Field(default=None, min_length=1, max_length=20_000)
    stem: str = Field(min_length=1, max_length=5_000)
    option_a: str = Field(min_length=1, max_length=1_000)
    option_b: str = Field(min_length=1, max_length=1_000)
    option_c: str = Field(min_length=1, max_length=1_000)
    option_d: str = Field(min_length=1, max_length=1_000)
    option_e: str | None = Field(default=None, min_length=1, max_length=1_000)
    correct_option: OptionLabel
    explanation: str = Field(min_length=1, max_length=10_000)
    difficulty: Literal["EASY", "MEDIUM", "HARD"]

    def options(self) -> list[str]:
        found = [self.option_a, self.option_b, self.option_c, self.option_d, self.option_e]
        return [o for o in found if o is not None]

    @model_validator(mode="after")
    def valid_options(self):
        options = self.options()
        if len(set(options)) != len(options):
            raise ValueError("Options must be different from each other.")
        if self.correct_option == "E" and self.option_e is None:
            raise ValueError("The correct option must be one of the options.")
        return self


class QuestionIn(StrictModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID | None = None
    source_id: uuid.UUID
    origin: Origin
    paper_id: uuid.UUID | None = None
    paper_number: int | None = Field(default=None, ge=1, le=500)
    content: VersionIn

    @model_validator(mode="after")
    def origin_consistent(self):
        placed = (self.paper_id is not None, self.paper_number is not None)
        if self.origin == "PAST" and not all(placed):
            raise ValueError("A past question needs its paper and question number.")
        if self.origin == "PRACTICE" and any(placed):
            raise ValueError("A practice question cannot be linked to a real paper.")
        if self.origin == "PRACTICE" and self.content.option_e is not None:
            raise ValueError("Practice questions have exactly four options.")
        return self


class ValidationIn(StrictModel):
    version: int = Field(ge=1)
    chosen_option: OptionLabel
    single_answer: bool
    explanation_correct: bool
    notes: str | None = Field(default=None, max_length=1_000)


class PublishIn(StrictModel):
    version: int = Field(ge=1)


class WithdrawIn(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


class VersionOut(ResponseModel):
    id: uuid.UUID
    number: int
    passage: str | None
    stem: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    option_e: str | None
    correct_option: OptionLabel
    explanation: str
    difficulty: str
    created_by: uuid.UUID | None
    ai_provider: str | None
    ai_model: str | None
    created_at: datetime


class ValidationOut(ResponseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    method: Literal["HUMAN", "AI"]
    validator_id: uuid.UUID | None
    ai_provider: str | None
    ai_model: str | None
    chosen_option: OptionLabel | None
    single_answer: bool
    explanation_correct: bool
    quality_ok: bool | None
    passed: bool
    owner_validated: bool
    notes: str | None
    created_at: datetime


class QuestionOut(ResponseModel):
    id: uuid.UUID
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID | None
    origin: Origin
    created_with: Literal["HUMAN", "AI"]
    paper_id: uuid.UUID | None
    paper_number: int | None
    source_id: uuid.UUID
    status: QuestionStatus
    published_version_id: uuid.UUID | None
    generation_job_id: uuid.UUID | None
    created_by: uuid.UUID | None
    created_at: datetime


class QuestionDetailOut(QuestionOut):
    versions: list[VersionOut]
    validations: list[ValidationOut]
