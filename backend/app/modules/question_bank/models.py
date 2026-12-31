"""Question bank. A question's wording lives in append-only versions; publishing points at one validated version."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow

# Licences that allow a paid service to show the material. Non-commercial and no-derivatives licences do not.
OPEN_LICENCES = ("CC0-1.0", "CC-BY-3.0", "CC-BY-4.0", "CC-BY-SA-3.0", "CC-BY-SA-4.0", "PUBLIC-DOMAIN")
WRITTEN_PERMISSION = "WRITTEN-PERMISSION"
ORIGINAL_WORK = "PREPZENTRA-ORIGINAL"


class ExamPaper(UUIDPk, Timestamps, Base):
    """A real paper that was sat: examination, subject, year and sitting."""

    __tablename__ = "exam_papers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["examination_id", "subject_id"],
            ["academic_examination_subjects.examination_id", "academic_examination_subjects.subject_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("examination_id", "subject_id", "year", "sitting"),
        UniqueConstraint("id", "examination_id", "subject_id"),
        CheckConstraint("year BETWEEN 1950 AND 2100", name="year_valid"),
        CheckConstraint("sitting ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="sitting_format"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    sitting: Mapped[str] = mapped_column(String(40), default="MAIN", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)


class QuestionSource(UUIDPk, Timestamps, Base):
    """Where questions came from and the licence that lets us use them. Terms never change after creation."""

    __tablename__ = "question_sources"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("length(trim(rights_holder)) > 0", name="holder_not_blank"),
        CheckConstraint(
            check_in("licence", (*OPEN_LICENCES, WRITTEN_PERMISSION, ORIGINAL_WORK)), name="licence_valid"
        ),
        CheckConstraint(
            f"(licence = '{ORIGINAL_WORK}') OR "
            f"(licence = '{WRITTEN_PERMISSION}' AND evidence_reference IS NOT NULL) OR "
            f"(licence NOT IN ('{ORIGINAL_WORK}', '{WRITTEN_PERMISSION}') "
            "AND source_url IS NOT NULL AND attribution IS NOT NULL)",
            name="licence_evidence",
        ),
        CheckConstraint(check_in("status", ("DRAFT", "APPROVED", "WITHDRAWN")), name="status_valid"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND NOT owner_approved) OR "
            "(status IN ('APPROVED', 'WITHDRAWN') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND (reviewed_by <> created_by) <> owner_approved)",
            name="review_valid",
        ),
    )

    title: Mapped[str] = mapped_column(String(240), nullable=False)
    rights_holder: Mapped[str] = mapped_column(String(200), nullable=False)
    licence: Mapped[str] = mapped_column(String(32), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500))
    attribution: Mapped[str | None] = mapped_column(String(500))  # credit line shown to candidates
    evidence_reference: Mapped[str | None] = mapped_column(String(240))  # where the written permission is filed
    valid_until: Mapped[datetime | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()
    owner_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )  # the super admin approved a record they created


class Question(UUIDPk, Timestamps, Base):
    __tablename__ = "questions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["examination_id", "subject_id"],
            ["academic_examination_subjects.examination_id", "academic_examination_subjects.subject_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["topic_id", "subject_id"], ["academic_topics.id", "academic_topics.subject_id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["subtopic_id", "topic_id"],
            ["academic_subtopics.id", "academic_subtopics.topic_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["paper_id", "examination_id", "subject_id"],
            ["exam_papers.id", "exam_papers.examination_id", "exam_papers.subject_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["published_version_id", "id"],
            ["question_versions.id", "question_versions.question_id"],
            name="fk_questions_published_version",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        # Carries `passed`, so the database itself refuses to publish on a failed or missing validation.
        ForeignKeyConstraint(
            ["published_validation_id", "published_version_id", "published_passed"],
            ["question_validations.id", "question_validations.version_id", "question_validations.passed"],
            name="fk_questions_published_validation",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        UniqueConstraint("paper_id", "paper_number"),
        CheckConstraint(check_in("origin", ("PAST", "PRACTICE")), name="origin_valid"),
        CheckConstraint(check_in("created_with", ("HUMAN", "AI")), name="created_with_valid"),
        CheckConstraint(
            "(origin = 'PAST' AND paper_id IS NOT NULL AND paper_number IS NOT NULL AND created_with = 'HUMAN') OR "
            "(origin = 'PRACTICE' AND paper_id IS NULL AND paper_number IS NULL)",
            name="origin_consistent",
        ),
        CheckConstraint(
            "(created_with = 'AI' AND generation_job_id IS NOT NULL AND created_by IS NULL) OR "
            "(created_with = 'HUMAN' AND generation_job_id IS NULL AND created_by IS NOT NULL)",
            name="author_valid",
        ),
        CheckConstraint("paper_number BETWEEN 1 AND 500", name="paper_number_valid"),
        CheckConstraint(check_in("status", ("DRAFT", "PUBLISHED", "WITHDRAWN")), name="status_valid"),
        CheckConstraint(
            "(status = 'PUBLISHED' AND published_version_id IS NOT NULL AND published_validation_id IS NOT NULL "
            "AND published_passed IS NOT NULL AND published_passed AND published_fingerprint IS NOT NULL) OR "
            "(status <> 'PUBLISHED' AND published_version_id IS NULL AND published_validation_id IS NULL "
            "AND published_passed IS NULL AND published_fingerprint IS NULL)",
            name="publication_valid",
        ),
        Index("ix_questions_selection", "examination_id", "subject_id", "topic_id", "status"),
        Index("ix_questions_source_id", "source_id"),
        Index("ix_questions_generation_job_id", "generation_job_id"),
        # Real papers do repeat questions between years; practice questions must not.
        Index(
            "uq_questions_practice_fingerprint",
            "examination_id",
            "subject_id",
            "published_fingerprint",
            unique=True,
            postgresql_where=text("origin = 'PRACTICE'"),
        ),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    topic_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    subtopic_id: Mapped[uuid.UUID | None] = mapped_column()
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    created_with: Mapped[str] = mapped_column(String(16), nullable=False)
    paper_id: Mapped[uuid.UUID | None] = mapped_column()
    paper_number: Mapped[int | None] = mapped_column(SmallInteger)
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("question_sources.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    published_version_id: Mapped[uuid.UUID | None] = mapped_column()
    published_validation_id: Mapped[uuid.UUID | None] = mapped_column()
    published_passed: Mapped[bool | None] = mapped_column(Boolean)
    published_fingerprint: Mapped[str | None] = mapped_column(String(64))
    generation_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("question_jobs.id", ondelete="RESTRICT"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))  # empty for AI


_PAIRS = [(a, b) for i, a in enumerate("abcde") for b in "abcde"[i + 1 :]]


class QuestionVersion(UUIDPk, Base):
    """Append-only (database trigger). Holds the answer, so never serialise it to candidates directly."""

    __tablename__ = "question_versions"
    __table_args__ = (
        UniqueConstraint("question_id", "number"),
        UniqueConstraint("id", "question_id"),
        CheckConstraint("number >= 1", name="number_valid"),
        CheckConstraint(
            " AND ".join(f"length(trim({c})) > 0" for c in ("stem", "explanation", *(f"option_{o}" for o in "abcde"))),
            name="text_not_blank",
        ),
        CheckConstraint(
            " AND ".join(f"trim(option_{a}) <> trim(option_{b})" for a, b in _PAIRS), name="options_distinct"
        ),
        CheckConstraint(
            "correct_option IN ('A', 'B', 'C', 'D') OR (correct_option = 'E' AND option_e IS NOT NULL)",
            name="correct_option_valid",
        ),
        CheckConstraint(
            "(created_by IS NULL) = (ai_provider IS NOT NULL) AND (ai_provider IS NULL) = (ai_model IS NULL)",
            name="author_valid",
        ),
        CheckConstraint(check_in("difficulty", ("EASY", "MEDIUM", "HARD")), name="difficulty_valid"),
    )

    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    passage: Mapped[str | None] = mapped_column(Text)  # comprehension text or shared instructions
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    option_a: Mapped[str] = mapped_column(String(1000), nullable=False)
    option_b: Mapped[str] = mapped_column(String(1000), nullable=False)
    option_c: Mapped[str] = mapped_column(String(1000), nullable=False)
    option_d: Mapped[str] = mapped_column(String(1000), nullable=False)
    option_e: Mapped[str | None] = mapped_column(String(1000))  # only for real papers that have five options
    correct_option: Mapped[str] = mapped_column(String(1), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    ai_provider: Mapped[str | None] = mapped_column(String(32))
    ai_model: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))  # empty for AI
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class QuestionValidation(UUIDPk, Base):
    """Append-only (database trigger). `passed` is worked out by the server, never sent by the validator."""

    __tablename__ = "question_validations"
    __table_args__ = (
        UniqueConstraint("id", "version_id", "passed"),
        CheckConstraint("chosen_option IN ('A', 'B', 'C', 'D', 'E')", name="chosen_option_valid"),
        CheckConstraint(
            "NOT passed OR (chosen_option IS NOT NULL AND single_answer AND explanation_correct "
            "AND quality_ok IS NOT FALSE)",
            name="passed_consistent",
        ),
        CheckConstraint(
            "(method = 'HUMAN' AND validator_id IS NOT NULL AND chosen_option IS NOT NULL "
            "AND ai_provider IS NULL AND ai_model IS NULL AND quality_ok IS NULL) OR "
            "(method = 'AI' AND validator_id IS NULL AND ai_provider IS NOT NULL AND ai_model IS NOT NULL "
            "AND quality_ok IS NOT NULL AND NOT owner_validated)",
            name="method_valid",
        ),
        Index("ix_question_validations_version_created", "version_id", "created_at"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=False
    )
    method: Mapped[str] = mapped_column(String(16), default="HUMAN", server_default=text("'HUMAN'"), nullable=False)
    validator_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    ai_provider: Mapped[str | None] = mapped_column(String(32))  # never the provider that wrote the question
    ai_model: Mapped[str | None] = mapped_column(String(80))
    chosen_option: Mapped[str | None] = mapped_column(String(1))  # an AI check may find no correct option
    single_answer: Mapped[bool] = mapped_column(Boolean, nullable=False)
    explanation_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    quality_ok: Mapped[bool | None] = mapped_column(Boolean)  # AI checks: on topic, clear, exam standard, not repeated
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    owner_validated: Mapped[bool] = mapped_column(Boolean, nullable=False)  # super admin checked their own question
    notes: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
