"""Record independently reviewed academic source and rights assertions.

Revision ID: 0035
Revises: 0034
"""

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

PERMISSIONS = {
    "academic.evidence.read": "View academic source and rights evidence references",
    "academic.evidence.submit": "Submit academic source and rights evidence for review",
    "academic.evidence.review": "Attest and withdraw academic source and rights evidence",
}
GRANTS = {
    "publisher": ("academic.evidence.read", "academic.evidence.submit"),
    "administrator": ("academic.evidence.read", "academic.evidence.review"),
    "super_admin": tuple(PERMISSIONS),
}


def upgrade() -> None:
    op.create_table(
        "academic_evidence",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "syllabus_id",
            UUID(as_uuid=True),
            sa.ForeignKey("academic_syllabus_versions.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "requirement_id",
            UUID(as_uuid=True),
            sa.ForeignKey("academic_admission_requirements.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "combination_examination_id",
            UUID(as_uuid=True),
            sa.ForeignKey("academic_combination_examinations.id", ondelete="RESTRICT"),
        ),
        sa.Column("permitted_use", sa.String(24), nullable=False),
        sa.Column("rights_holder", sa.String(200), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("evidence_reference", sa.String(240), nullable=False),
        sa.Column("territory", sa.String(120), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("withdrawn_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "(CASE WHEN syllabus_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN requirement_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN combination_examination_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name=op.f("ck_academic_evidence_one_target"),
        ),
        sa.CheckConstraint(
            "permitted_use IN ('REFERENCE', 'REPRODUCE', 'DISTRIBUTE', 'ADAPT', 'AI_PROCESS')",
            name=op.f("ck_academic_evidence_use_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ATTESTED', 'WITHDRAWN')", name=op.f("ck_academic_evidence_status_valid")
        ),
        sa.CheckConstraint(
            "length(trim(rights_holder)) > 0", name=op.f("ck_academic_evidence_holder_not_blank")
        ),
        sa.CheckConstraint(
            "length(trim(source_reference)) > 0", name=op.f("ck_academic_evidence_source_not_blank")
        ),
        sa.CheckConstraint(
            "length(trim(evidence_reference)) > 0", name=op.f("ck_academic_evidence_evidence_not_blank")
        ),
        sa.CheckConstraint(
            "length(trim(territory)) > 0", name=op.f("ck_academic_evidence_territory_not_blank")
        ),
        sa.CheckConstraint("valid_until > valid_from", name=op.f("ck_academic_evidence_valid_interval")),
        sa.CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND withdrawn_by IS NULL AND withdrawn_at IS NULL) OR (status = 'ATTESTED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_by <> created_by AND withdrawn_by IS NULL AND withdrawn_at IS NULL) OR (status = 'WITHDRAWN' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_by <> created_by AND withdrawn_by IS NOT NULL AND withdrawn_at IS NOT NULL)",
            name=op.f("ck_academic_evidence_review_state_valid"),
        ),
    )
    for column in ("syllabus_id", "requirement_id", "combination_examination_id"):
        op.create_index(f"ix_academic_evidence_{column}", "academic_evidence", [column])
    conn = op.get_bind()
    for code, description in PERMISSIONS.items():
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) VALUES (:id, :code, :description) ON CONFLICT (code) DO NOTHING"
            ),
            {"id": uuid.uuid4(), "code": code, "description": description},
        )
    for role, codes in GRANTS.items():
        conn.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r CROSS JOIN permissions p WHERE r.name = :role AND p.code = ANY(:codes) ON CONFLICT DO NOTHING"
            ),
            {"role": role, "codes": list(codes)},
        )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = ANY(:codes))"
        ),
        {"codes": list(PERMISSIONS)},
    )
    conn.execute(sa.text("DELETE FROM permissions WHERE code = ANY(:codes)"), {"codes": list(PERMISSIONS)})
    op.drop_table("academic_evidence")
