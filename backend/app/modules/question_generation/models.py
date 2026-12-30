"""Background question generation: how many questions each subject needs, what it should cover, and the job queue."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in


def _exam_subject() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["examination_id", "subject_id"],
        ["academic_examination_subjects.examination_id", "academic_examination_subjects.subject_id"],
        ondelete="RESTRICT",
    )


class PracticeSetting(Timestamps, Base):
    """Per exam subject: questions in one practice session, and how many the bank should hold."""

    __tablename__ = "exam_practice_settings"
    __table_args__ = (
        _exam_subject(),
        CheckConstraint("session_size BETWEEN 5 AND 100", name="session_size_valid"),
        CheckConstraint("bank_target BETWEEN session_size AND 5000", name="bank_target_valid"),
        CheckConstraint("mock_seconds_per_question BETWEEN 15 AND 300", name="mock_time_valid"),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    session_size: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    bank_target: Mapped[int] = mapped_column(Integer, nullable=False)
    mock_seconds_per_question: Mapped[int] = mapped_column(
        SmallInteger, default=60, server_default=text("60"), nullable=False
    )
    auto_generate: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class SyllabusReference(UUIDPk, Timestamps, Base):
    """An official syllabus that topics are taken from. Its text is removed once read; only facts are kept."""

    __tablename__ = "syllabus_references"
    __table_args__ = (
        _exam_subject(),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint(check_in("status", ("PENDING", "READY", "FAILED")), name="status_valid"),
        CheckConstraint("status = 'PENDING' OR content IS NULL", name="content_removed"),
        CheckConstraint("status <> 'READY' OR content_hash IS NOT NULL", name="ready_has_hash"),
        Index("ix_syllabus_references_exam_subject", "examination_id", "subject_id"),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    content: Mapped[str | None] = mapped_column(Text)  # pasted text, for syllabuses that cannot be fetched
    content_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)


class ExamTopic(Timestamps, Base):
    """A topic this examination tests in this subject, with a short outline written in our own words."""

    __tablename__ = "exam_topics"
    __table_args__ = (
        _exam_subject(),
        ForeignKeyConstraint(
            ["topic_id", "subject_id"], ["academic_topics.id", "academic_topics.subject_id"], ondelete="RESTRICT"
        ),
        CheckConstraint("length(trim(outline)) > 0", name="outline_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
        Index("ix_exam_topics_subject_id", "subject_id", "examination_id"),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    topic_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    outline: Mapped[str] = mapped_column(String(800), nullable=False)
    reference_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("syllabus_references.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class QuestionJob(UUIDPk, Timestamps, Base):
    """One piece of background AI work. `runs` is a fencing token: a runner that lost its lease can write nothing."""

    __tablename__ = "question_jobs"
    __table_args__ = (
        _exam_subject(),
        ForeignKeyConstraint(
            ["examination_id", "topic_id"], ["exam_topics.examination_id", "exam_topics.topic_id"], ondelete="RESTRICT"
        ),
        CheckConstraint(
            "(kind = 'RESEARCH' AND reference_id IS NOT NULL AND topic_id IS NULL) OR "
            "(kind = 'GENERATE' AND topic_id IS NOT NULL AND reference_id IS NULL)",
            name="kind_valid",
        ),
        CheckConstraint(check_in("status", ("QUEUED", "RUNNING", "DONE", "FAILED")), name="status_valid"),
        CheckConstraint("requested BETWEEN 0 AND 20", name="requested_valid"),
        CheckConstraint("status <> 'RUNNING' OR lease_until IS NOT NULL", name="running_has_lease"),
        # At most one unfinished job per topic and per syllabus, however many workers plan at once.
        Index("uq_question_jobs_active_topic", "examination_id", "topic_id", unique=True,
              postgresql_where=text("kind = 'GENERATE' AND status IN ('QUEUED', 'RUNNING')")),
        Index("uq_question_jobs_active_reference", "reference_id", unique=True,
              postgresql_where=text("kind = 'RESEARCH' AND status IN ('QUEUED', 'RUNNING')")),
        Index("ix_question_jobs_status_created", "status", "created_at"),
        Index("ix_question_jobs_topic_finished", "examination_id", "topic_id", "finished_at"),
    )

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    examination_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    topic_id: Mapped[uuid.UUID | None] = mapped_column()
    reference_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("syllabus_references.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(16), default="QUEUED", nullable=False)
    requested: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    drafted_at: Mapped[datetime | None] = mapped_column()  # drafts are saved: a retry goes straight to checking
    discarded: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)  # malformed or repeated, not saved
    published: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)  # failures so far
    runs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    not_before: Mapped[datetime | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column()
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0"), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(300))
    finished_at: Mapped[datetime | None] = mapped_column()
