"""Practice sessions. A session fixes its questions, their exact versions and option order when it starts."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow

REASONS = ("WRONG_ANSWER", "WRONG_EXPLANATION", "UNCLEAR", "OFF_SYLLABUS", "OTHER")


class PracticeSession(UUIDPk, Timestamps, Base):
    __tablename__ = "practice_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["examination_id", "subject_id"],
            ["academic_examination_subjects.examination_id", "academic_examination_subjects.subject_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(check_in("mode", ("LEARNING", "MOCK")), name="mode_valid"),
        CheckConstraint(check_in("status", ("ACTIVE", "COMPLETED")), name="status_valid"),
        CheckConstraint("(mode = 'MOCK') = (deadline_at IS NOT NULL)", name="mock_has_deadline"),
        CheckConstraint("total BETWEEN 1 AND 200", name="total_valid"),
        CheckConstraint(
            "(status = 'ACTIVE' AND finished_at IS NULL AND score IS NULL AND answered IS NULL AND marked_out_of IS NULL) "
            "OR (status = 'COMPLETED' AND finished_at IS NOT NULL AND score BETWEEN 0 AND answered "
            "AND answered <= marked_out_of AND marked_out_of <= total)",
            name="result_valid",
        ),
        # One unfinished session per subject: it is resumed, not duplicated.
        Index("uq_practice_sessions_active", "user_id", "examination_id", "subject_id", unique=True,
              postgresql_where=text("status = 'ACTIVE'")),
        Index("ix_practice_sessions_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    examination_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    total: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    deadline_at: Mapped[datetime | None] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column()
    score: Mapped[int | None] = mapped_column(SmallInteger)
    answered: Mapped[int | None] = mapped_column(SmallInteger)
    marked_out_of: Mapped[int | None] = mapped_column(SmallInteger)  # leaves out unanswered questions since withdrawn


class PracticeItem(Base):
    """One question of a session, and the candidate's answer to it."""

    __tablename__ = "practice_items"
    __table_args__ = (
        ForeignKeyConstraint(["version_id", "question_id"], ["question_versions.id", "question_versions.question_id"],
                             ondelete="RESTRICT"),
        UniqueConstraint("session_id", "question_id"),
        CheckConstraint("option_order ~ '^[A-E]{4,5}$'", name="option_order_valid"),
        CheckConstraint("position(chosen_option in option_order) > 0", name="chosen_option_valid"),
        CheckConstraint("(chosen_option IS NULL) = (answered_at IS NULL) AND (chosen_option IS NULL) = (is_correct IS NULL)",
                        name="answer_valid"),
        Index("ix_practice_items_question_id", "question_id"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("practice_sessions.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    option_order: Mapped[str] = mapped_column(String(5), nullable=False)  # "CADB": option C is shown as A
    chosen_option: Mapped[str | None] = mapped_column(String(1))  # the stored letter, not the one shown
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
    answered_at: Mapped[datetime | None] = mapped_column()


class PracticeBookmark(Base):
    __tablename__ = "practice_bookmarks"
    __table_args__ = (Index("ix_practice_bookmarks_question_id", "question_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class QuestionReport(UUIDPk, Timestamps, Base):
    """A candidate says something is wrong with a question. Staff decide."""

    __tablename__ = "question_reports"
    __table_args__ = (
        ForeignKeyConstraint(["version_id", "question_id"], ["question_versions.id", "question_versions.question_id"],
                             ondelete="RESTRICT"),
        CheckConstraint(check_in("reason", REASONS), name="reason_valid"),
        CheckConstraint(check_in("status", ("OPEN", "UPHELD", "DISMISSED")), name="status_valid"),
        CheckConstraint("(status = 'OPEN') = (resolved_by IS NULL) AND (status = 'OPEN') = (resolved_at IS NULL)",
                        name="resolution_valid"),
        Index("uq_question_reports_open", "user_id", "question_id", unique=True, postgresql_where=text("status = 'OPEN'")),
        Index("ix_question_reports_status_created", "status", "created_at"),
        Index("ix_question_reports_question_id", "question_id"),
    )

    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))  # empty once erased
    reason: Mapped[str] = mapped_column(String(24), nullable=False)
    details: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), default="OPEN", nullable=False)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    resolved_at: Mapped[datetime | None] = mapped_column()
    resolution_note: Mapped[str | None] = mapped_column(String(500))
