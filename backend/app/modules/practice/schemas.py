"""What candidates send and receive. `QuestionOut` has no answer; `ResultOut` appears only once it may be shown."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.core.schemas import ResponseModel, StrictModel

Mode = Literal["LEARNING", "MOCK"]
Letter = Literal["A", "B", "C", "D", "E"]
Difficulty = Literal["EASY", "MEDIUM", "HARD"]
Reason = Literal["WRONG_ANSWER", "WRONG_EXPLANATION", "UNCLEAR", "OFF_SYLLABUS", "OTHER"]


class SubjectOut(ResponseModel):
    subject_id: uuid.UUID
    name: str
    session_size: int
    mock_minutes: int
    available: int
    ready: bool  # enough questions for one full session


class ExamOut(ResponseModel):
    examination_id: uuid.UUID
    code: str
    body: str
    name: str
    has_access: bool
    subjects: list[SubjectOut]


class PublicSubjectOut(ResponseModel):
    subject_id: uuid.UUID
    name: str
    session_size: int
    mock_minutes: int
    has_questions: bool
    ready: bool


class PublicExamOut(ResponseModel):
    examination_id: uuid.UUID
    code: str
    body: str
    name: str
    subjects: list[PublicSubjectOut]


class TopicChoiceOut(ResponseModel):
    topic_id: uuid.UUID
    name: str
    available: int


class PaperChoiceOut(ResponseModel):
    paper_id: uuid.UUID
    year: int
    sitting: str
    available: int


class SubjectChoicesOut(ResponseModel):
    topics: list[TopicChoiceOut]
    papers: list[PaperChoiceOut]


class SessionIn(StrictModel):
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    mode: Mode = "LEARNING"
    topic_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    difficulty: Difficulty | None = None
    choose_from: Literal["ALL", "INCORRECT", "BOOKMARKED"] = "ALL"
    paper_id: uuid.UUID | None = None
    size: int | None = Field(default=None, ge=1, le=100)

    @model_validator(mode="after")
    def compatible(self):
        filtered = bool(self.topic_ids or self.difficulty or self.choose_from != "ALL" or self.size)
        if self.paper_id and filtered:
            raise ValueError("A past paper is taken whole, without other filters.")
        if self.mode == "MOCK" and filtered:
            raise ValueError("A mock examination covers the whole subject at full length.")
        return self


class ItemStateOut(ResponseModel):
    position: int
    state: Literal["UNANSWERED", "ANSWERED", "CORRECT", "INCORRECT", "REMOVED"]


class SessionOut(ResponseModel):
    id: uuid.UUID
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    mode: Mode
    status: Literal["ACTIVE", "COMPLETED"]
    total: int
    deadline_at: datetime | None
    created_at: datetime
    finished_at: datetime | None
    score: int | None
    answered: int | None
    marked_out_of: int | None


class SessionDetailOut(SessionOut):
    server_time: datetime  # the countdown uses this, not the device's clock
    items: list[ItemStateOut]


class OptionOut(ResponseModel):
    label: Letter
    text: str


class ResultOut(ResponseModel):
    correct: bool | None  # empty if the question was not answered
    correct_option: Letter
    explanation: str


class QuestionOut(ResponseModel):
    question_id: uuid.UUID
    position: int
    total: int
    kind: Literal["PAST", "PRACTICE"]
    written_with_ai: bool
    paper_year: int | None
    topic: str
    difficulty: Difficulty
    passage: str | None
    stem: str
    options: list[OptionOut]
    chosen_option: Letter | None
    bookmarked: bool
    attribution: str | None
    result: ResultOut | None


class AnswerIn(StrictModel):
    option: Letter


class AnswerOut(ResponseModel):
    saved: bool = True
    chosen_option: Letter
    session_completed: bool
    result: ResultOut | None  # empty in a mock until it is finished


class BookmarkOut(ResponseModel):
    question_id: uuid.UUID
    topic: str
    stem: str
    created_at: datetime


class ProgressRow(ResponseModel):
    id: uuid.UUID
    name: str
    answered: int
    correct: int
    percent: int
    last_answered_at: datetime


class ProgressOut(ResponseModel):
    subjects: list[ProgressRow]


class TopicProgressOut(ResponseModel):
    topics: list[ProgressRow]


class ReportIn(StrictModel):
    reason: Reason
    details: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def other_is_explained(self):
        if self.reason == "OTHER" and not self.details:
            raise ValueError("Please say what is wrong.")
        return self


class ReportReceivedOut(ResponseModel):
    id: uuid.UUID
    status: Literal["OPEN", "UPHELD", "DISMISSED"]


class ReportOut(ReportReceivedOut):
    question_id: uuid.UUID
    version_id: uuid.UUID
    reason: Reason
    details: str | None
    created_at: datetime
    resolved_at: datetime | None
    resolution_note: str | None


class ResolveIn(StrictModel):
    status: Literal["UPHELD", "DISMISSED"]
    note: str = Field(min_length=3, max_length=500)
