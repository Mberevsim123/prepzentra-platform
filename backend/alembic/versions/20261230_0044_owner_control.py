"""Only the super admin assigns roles, and may approve their own plans, syllabuses and evidence.

A self-approval is marked `owner_approved`; the checks still refuse one that is not marked. The application sets the
mark only for the super admin.

Revision ID: 0044
Revises: 0043
"""

import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None

_REVIEW = (
    "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL{draft}) OR "
    "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
    "reviewed_at IS NOT NULL AND {independent})"
)
_EVIDENCE = (
    "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND withdrawn_by IS NULL "
    "AND withdrawn_at IS NULL{draft}) OR "
    "(status = 'ATTESTED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND {independent} "
    "AND withdrawn_by IS NULL AND withdrawn_at IS NULL) OR "
    "(status = 'WITHDRAWN' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND {independent} "
    "AND withdrawn_by IS NOT NULL AND withdrawn_at IS NOT NULL)"
)
CHECKS = {
    "exam_subscription_plans": ("review_valid", _REVIEW),
    "academic_syllabus_versions": ("review_valid", _REVIEW),
    "academic_evidence": ("review_state_valid", _EVIDENCE),
}
STRICT = {"draft": "", "independent": "reviewed_by <> created_by"}
OWNER = {
    "draft": " AND NOT owner_approved",
    "independent": "(reviewed_by <> created_by) <> owner_approved",
}


def _replace_check(table: str, terms: dict[str, str]) -> None:
    name, template = CHECKS[table]
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, template.format(**terms))


def upgrade() -> None:
    for table in CHECKS:
        op.add_column(
            table, sa.Column("owner_approved", sa.Boolean(), nullable=False, server_default=sa.text("false"))
        )
        _replace_check(table, OWNER)
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'roles.assign') "
        "AND role_id IN (SELECT id FROM roles WHERE name <> 'super_admin')"
    )


def downgrade() -> None:
    conn = op.get_bind()
    for table in CHECKS:
        # Refuse to discard the record of who approved what.
        if conn.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table} WHERE owner_approved)")).scalar():  # noqa: S608
            raise RuntimeError(f"Cannot downgrade: {table} holds approvals the owner made of their own records.")
    for table in CHECKS:
        _replace_check(table, STRICT)
        op.drop_column(table, "owner_approved")
    op.execute(
        "INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'administrator' AND p.code = 'roles.assign' ON CONFLICT DO NOTHING"
    )
