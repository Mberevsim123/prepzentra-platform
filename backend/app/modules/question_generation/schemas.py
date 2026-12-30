from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.core.schemas import ResponseModel, StrictModel

JobStatus = Literal["QUEUED", "RUNNING", "DONE", "FAILED"]


class SettingIn(StrictModel):
    session_size: int = Field(ge=5, le=100)
    bank_target: int = Field(ge=5, le=5_000)
    auto_generate: bool
    mock_seconds_per_question: int | None = Field(default=None, ge=15, le=300)  # left out: not changed

    @model_validator(mode="after")
    def target_covers_a_session(self):
        if self.bank_target < self.session_size:
            raise ValueError("The bank target must be at least one full session.")
        return self


class SettingOut(ResponseModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    session_size: int
    bank_target: int
    mock_seconds_per_question: int
    auto_generate: bool


class ReferenceIn(StrictModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    title: str = Field(min_length=3, max_length=240)
    url: str = Field(max_length=500, pattern=r"^https?://\S+$")
    text: str | None = Field(default=None, min_length=100, max_length=60_000)


class ReferenceOut(ResponseModel):
    id: uuid.UUID
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    title: str
    url: str
    status: Literal["PENDING", "READY", "FAILED"]
    created_at: datetime


class TopicPatch(StrictModel):
    outline: str | None = Field(default=None, min_length=10, max_length=800)
    status: Literal["ACTIVE", "ARCHIVED"] | None = None


class TopicOut(ResponseModel):
    topic_id: uuid.UUID
    name: str
    outline: str
    status: Literal["ACTIVE", "ARCHIVED"]
    published: int
    target: int


class CoverageOut(ResponseModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    body: str
    subject: str
    topics: int
    published: int
    session_size: int
    bank_target: int
    mock_seconds_per_question: int
    auto_generate: bool
    ready: bool  # enough published questions for one full session


class CoverageList(ResponseModel):
    items: list[CoverageOut]


class TopicList(ResponseModel):
    items: list[TopicOut]


class JobOut(ResponseModel):
    id: uuid.UUID
    kind: Literal["RESEARCH", "GENERATE"]
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    topic_id: uuid.UUID | None
    reference_id: uuid.UUID | None
    status: JobStatus
    requested: int
    discarded: int
    published: int
    attempts: int
    cost_usd: Decimal
    error_code: str | None
    error_message: str | None
    not_before: datetime | None
    created_at: datetime
    finished_at: datetime | None
