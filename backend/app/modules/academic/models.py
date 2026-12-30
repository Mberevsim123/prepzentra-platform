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
from sqlalchemy.dialects.postgresql import JSONB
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
        Index("ix_academic_examination_subjects_subject_exam", "subject_id", "examination_id"),
    )

    examination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_examinations.id", ondelete="RESTRICT"), primary_key=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_subjects.id", ondelete="RESTRICT"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class Topic(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_topics"
    __table_args__ = (
        UniqueConstraint("subject_id", "code"),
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
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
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


class AcademicInstitution(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_institutions"
    __table_args__ = (
        UniqueConstraint("country_id", "code"),
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    country_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_countries.id", ondelete="RESTRICT"), nullable=False
    )
    marketplace_institution_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="SET NULL"), unique=True
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class AcademicUnit(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_units"
    __table_args__ = (
        UniqueConstraint("institution_id", "code"),
        UniqueConstraint("id", "institution_id"),
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("length(trim(unit_type)) > 0", name="type_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    institution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_institutions.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_type: Mapped[str] = mapped_column(String(80), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class AcademicProgramme(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_programmes"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class ProgrammeOffering(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_programme_offerings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["unit_id", "institution_id"],
            ["academic_units.id", "academic_units.institution_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("institution_id", "code"),
        Index("ix_academic_programme_offerings_programme_id", "programme_id"),
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
    )

    institution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_institutions.id", ondelete="RESTRICT"), nullable=False
    )
    programme_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_programmes.id", ondelete="RESTRICT"), nullable=False
    )
    unit_id: Mapped[uuid.UUID | None] = mapped_column()
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)


class AdmissionRequirement(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_admission_requirements"
    __table_args__ = (
        UniqueConstraint(
            "offering_id", "cycle", "entry_route", "version", name="uq_admission_requirement_version"
        ),
        CheckConstraint("length(trim(cycle)) > 0", name="cycle_not_blank"),
        CheckConstraint("length(trim(entry_route)) > 0", name="route_not_blank"),
        CheckConstraint("length(trim(version)) > 0", name="version_not_blank"),
        CheckConstraint("length(trim(summary)) > 0", name="summary_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint("length(trim(rights_reference)) > 0", name="rights_not_blank"),
        CheckConstraint(check_in("status", ("DRAFT", "APPROVED", "ARCHIVED")), name="status_valid"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
            name="review_valid",
        ),
        CheckConstraint(
            "(NOT is_selected AND selected_by IS NULL AND selected_at IS NULL) OR "
            "(is_selected AND status = 'APPROVED' AND selected_by IS NOT NULL AND selected_at IS NOT NULL "
            "AND selected_by <> created_by)",
            name="selection_valid",
        ),
        Index(
            "uq_academic_requirement_selected_scope",
            "offering_id",
            "cycle",
            "entry_route",
            unique=True,
            postgresql_where=text("is_selected"),
        ),
    )

    offering_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_programme_offerings.id", ondelete="RESTRICT"), nullable=False
    )
    cycle: Mapped[str] = mapped_column(String(80), nullable=False)
    entry_route: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    summary: Mapped[str] = mapped_column(String(4000), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    rights_reference: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()
    is_selected: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    selected_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    selected_at: Mapped[datetime | None] = mapped_column()


class SubjectCombination(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_subject_combinations"
    __table_args__ = (
        UniqueConstraint("requirement_id", "code", name="uq_subject_combination_requirement_code"),
        CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name="code_format"),
        CheckConstraint("optional_count >= 0 AND optional_count <= 20", name="optional_count_valid"),
        CheckConstraint(check_in("status", ("DRAFT", "APPROVED", "ARCHIVED")), name="status_valid"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
            name="review_valid",
        ),
    )

    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_admission_requirements.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    optional_count: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()


class SubjectCombinationMember(Base):
    __tablename__ = "academic_subject_combination_members"
    __table_args__ = (
        CheckConstraint(check_in("role", ("REQUIRED", "OPTIONAL")), name="role_valid"),
        Index("ix_subject_combination_members_subject", "subject_id"),
    )

    combination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_subject_combinations.id", ondelete="RESTRICT"), primary_key=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_subjects.id", ondelete="RESTRICT"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)


class CombinationSnapshot(Base):
    __tablename__ = "academic_combination_snapshots"
    __table_args__ = (
        CheckConstraint("schema_version >= 1", name="schema_version_valid"),
        CheckConstraint("optional_count >= 0 AND optional_count <= 20", name="optional_count_valid"),
    )

    combination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_subject_combinations.id", ondelete="RESTRICT"), primary_key=True
    )
    schema_version: Mapped[int] = mapped_column(default=1, nullable=False)
    optional_count: Mapped[int] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class CombinationSnapshotMember(Base):
    __tablename__ = "academic_combination_snapshot_members"
    __table_args__ = (
        CheckConstraint(check_in("role", ("REQUIRED", "OPTIONAL")), name="role_valid"),
        CheckConstraint("length(trim(code)) > 0", name="code_not_blank"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
    )

    combination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_combination_snapshots.combination_id", ondelete="RESTRICT"), primary_key=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class CombinationExamination(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_combination_examinations"
    __table_args__ = (
        UniqueConstraint(
            "combination_id", "examination_id", "version", name="uq_combination_examination_version"
        ),
        Index("ix_academic_combination_examinations_exam", "examination_id"),
        CheckConstraint("length(trim(version)) > 0", name="version_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint("length(trim(rights_reference)) > 0", name="rights_not_blank"),
        CheckConstraint(check_in("status", ("DRAFT", "APPROVED", "ARCHIVED")), name="status_valid"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
            name="review_valid",
        ),
        CheckConstraint(
            "(NOT is_selected AND selected_by IS NULL AND selected_at IS NULL) OR "
            "(is_selected AND status = 'APPROVED' AND selected_by IS NOT NULL AND selected_at IS NOT NULL "
            "AND selected_by <> created_by)",
            name="selection_valid",
        ),
        Index(
            "uq_academic_combination_exam_selected_scope",
            "combination_id",
            "examination_id",
            unique=True,
            postgresql_where=text("is_selected"),
        ),
    )

    combination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_subject_combinations.id", ondelete="RESTRICT"), nullable=False
    )
    examination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_examinations.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    rights_reference: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()
    is_selected: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    selected_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    selected_at: Mapped[datetime | None] = mapped_column()


class AcademicEvidence(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_evidence"
    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN syllabus_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN requirement_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN combination_examination_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="one_target",
        ),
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
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND withdrawn_by IS NULL AND withdrawn_at IS NULL) OR "
            "(status = 'ATTESTED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_by <> created_by "
            "AND withdrawn_by IS NULL AND withdrawn_at IS NULL) OR "
            "(status = 'WITHDRAWN' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_by <> created_by "
            "AND withdrawn_by IS NOT NULL AND withdrawn_at IS NOT NULL)",
            name="review_state_valid",
        ),
        Index("ix_academic_evidence_syllabus_id", "syllabus_id"),
        Index("ix_academic_evidence_requirement_id", "requirement_id"),
        Index("ix_academic_evidence_combination_examination_id", "combination_examination_id"),
    )

    syllabus_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("academic_syllabus_versions.id", ondelete="RESTRICT")
    )
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("academic_admission_requirements.id", ondelete="RESTRICT")
    )
    combination_examination_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("academic_combination_examinations.id", ondelete="RESTRICT")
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
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    withdrawn_at: Mapped[datetime | None] = mapped_column()


class AdmissionRuleSet(UUIDPk, Timestamps, Base):
    __tablename__ = "academic_admission_rule_sets"
    __table_args__ = (
        UniqueConstraint("requirement_id", "version", name="uq_admission_rule_set_version"),
        CheckConstraint("length(trim(version)) > 0", name="version_not_blank"),
        CheckConstraint("length(trim(source_reference)) > 0", name="source_not_blank"),
        CheckConstraint("jsonb_typeof(expression) = 'object'", name="expression_object"),
        CheckConstraint(check_in("status", ("DRAFT", "APPROVED", "ARCHIVED")), name="status_valid"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
            name="review_valid",
        ),
        CheckConstraint(
            "(NOT is_selected AND selected_by IS NULL AND selected_at IS NULL) OR "
            "(is_selected AND status = 'APPROVED' AND selected_by IS NOT NULL AND selected_at IS NOT NULL "
            "AND selected_by <> created_by)",
            name="selection_valid",
        ),
        Index(
            "uq_academic_rule_set_selected_requirement",
            "requirement_id",
            unique=True,
            postgresql_where=text("is_selected"),
        ),
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_admission_requirements.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    expression: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()
    is_selected: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    selected_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    selected_at: Mapped[datetime | None] = mapped_column()
