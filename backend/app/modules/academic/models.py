from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow


class Country(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_countries"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z]{2}$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    code: Mapped[str] = mapped_column(String(2), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class ExaminationBody(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_examination_bodies"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class BodyCountry(Timestamps, Base):
    __tablename__ = "academic_body_countries"
    __table_args__ = (
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
        Index("ix_academic_body_countries_country_body", "country_id", "body_id"),
    )

    body_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_examination_bodies.id", ondelete="RESTRICT"), primary_key=True
    )
    country_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_countries.id", ondelete="RESTRICT"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class Examination(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_examinations"
    __table_args__ = (
        UniqueConstraint("body_id", "code"),
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(
            "level_code IS NULL OR level_code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="level_code_format"
        ),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    body_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_examination_bodies.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    level_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class Subject(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_subjects"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class ExaminationSubject(Timestamps, Base):
    __tablename__ = "academic_examination_subjects"
    __table_args__ = (
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
        CheckConstraint("length(trim(display_name)) > 0", name="display_name_not_blank"),
        Index("ix_academic_examination_subjects_subject_exam", "subject_id", "examination_id"),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_examinations.id", ondelete="RESTRICT"), primary_key=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_subjects.id", ondelete="RESTRICT"), primary_key=True
    )
    display_name: Mapped[str | None] = mapped_column(String(200))  # this exam's own name, e.g. "Use of English"
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class Topic(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_topics"
    __table_args__ = (
        UniqueConstraint("subject_id", "code"),
        UniqueConstraint("id", "subject_id"),
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_subjects.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class Subtopic(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_subtopics"
    __table_args__ = (
        UniqueConstraint("topic_id", "code"),
        UniqueConstraint("id", "topic_id"),
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_topics.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class SyllabusVersion(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_syllabus_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["examination_id", "subject_id"],
            ["academic_examination_subjects.examination_id", "academic_examination_subjects.subject_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("examination_id", "subject_id", "version"),
        CheckConstraint("length(trim(version)) > 0", name="version_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint("length(trim(rights_reference)) > 0", name="rights_not_blank"),
        CheckConstraint(check_in("status", ("DRAFT", "APPROVED", "ARCHIVED")), name="status_valid"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND NOT owner_approved) OR "
            "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND (reviewed_by <> created_by) <> owner_approved)",
            name="review_valid",
        ),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    rights_reference: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()
    owner_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )  # the super admin approved a record they created


class SyllabusTopic(Timestamps, Base):
    __tablename__ = "academic_syllabus_topics"
    __table_args__ = (Index("ix_academic_syllabus_topics_topic_syllabus", "topic_id", "syllabus_id"),)

    syllabus_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_syllabus_versions.id", ondelete="RESTRICT"), primary_key=True
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_topics.id", ondelete="RESTRICT"), primary_key=True
    )


class SyllabusSubtopic(Timestamps, Base):
    __tablename__ = "academic_syllabus_subtopics"
    __table_args__ = (
        ForeignKeyConstraint(
            ["syllabus_id", "topic_id"],
            ["academic_syllabus_topics.syllabus_id", "academic_syllabus_topics.topic_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["subtopic_id", "topic_id"],
            ["academic_subtopics.id", "academic_subtopics.topic_id"],
            ondelete="RESTRICT",
        ),
        Index("ix_syllabus_subtopics_topic_syllabus", "topic_id", "syllabus_id"),
    )

    syllabus_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    subtopic_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    topic_id: Mapped[uuid.UUID] = mapped_column(nullable=False)


class SyllabusSnapshot(Base):
    __tablename__ = "academic_syllabus_snapshots"
    __table_args__ = (CheckConstraint("schema_version >= 1", name="schema_version_valid"),)

    syllabus_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_syllabus_versions.id", ondelete="RESTRICT"), primary_key=True
    )
    schema_version: Mapped[int] = mapped_column(default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class SyllabusSnapshotTopic(Base):
    __tablename__ = "academic_syllabus_snapshot_topics"
    __table_args__ = (
        CheckConstraint("length(trim(code)) > 0", name="code_not_blank"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
    )

    syllabus_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_syllabus_snapshots.syllabus_id", ondelete="RESTRICT"), primary_key=True
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class SyllabusSnapshotSubtopic(Base):
    __tablename__ = "academic_syllabus_snapshot_subtopics"
    __table_args__ = (
        ForeignKeyConstraint(
            ["syllabus_id", "topic_id"],
            ["academic_syllabus_snapshot_topics.syllabus_id", "academic_syllabus_snapshot_topics.topic_id"],
            ondelete="RESTRICT",
        ),
        Index("ix_syllabus_snapshot_subtopics_topic", "syllabus_id", "topic_id"),
        CheckConstraint("length(trim(code)) > 0", name="code_not_blank"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
    )

    syllabus_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    subtopic_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    topic_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class AcademicEvidence(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_evidence"
    __table_args__ = (
        CheckConstraint(
            check_in("permitted_use", ("REFERENCE", "REPRODUCE", "DISTRIBUTE", "ADAPT", "AI_PROCESS")),
            name="use_valid",
        ),
        CheckConstraint(check_in("status", ("DRAFT", "ATTESTED", "WITHDRAWN")), name="status_valid"),
        CheckConstraint("length(trim(rights_holder)) > 0", name="holder_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint("length(trim(evidence_reference)) > 0", name="evidence_not_blank"),
        CheckConstraint("length(trim(territory)) > 0", name="territory_not_blank"),
        CheckConstraint("valid_until > valid_from", name="valid_interval"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND withdrawn_by IS NULL AND withdrawn_at IS NULL "
            "AND NOT owner_approved) OR "
            "(status = 'ATTESTED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND (reviewed_by <> created_by) <> owner_approved "
            "AND withdrawn_by IS NULL AND withdrawn_at IS NULL) OR "
            "(status = 'WITHDRAWN' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND (reviewed_by <> created_by) <> owner_approved "
            "AND withdrawn_by IS NOT NULL AND withdrawn_at IS NOT NULL)",
            name="review_state_valid",
        ),
        Index("ix_academic_evidence_syllabus_id", "syllabus_id"),
    )

    syllabus_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_syllabus_versions.id", ondelete="RESTRICT"), nullable=False
    )
    permitted_use: Mapped[str] = mapped_column(String(24), nullable=False)
    rights_holder: Mapped[str] = mapped_column(String(200), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    evidence_reference: Mapped[str] = mapped_column(String(240), nullable=False)
    territory: Mapped[str] = mapped_column(String(120), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(nullable=False)
    valid_until: Mapped[datetime] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()
    owner_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )  # the super admin approved a record they created
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    withdrawn_at: Mapped[datetime | None] = mapped_column()


