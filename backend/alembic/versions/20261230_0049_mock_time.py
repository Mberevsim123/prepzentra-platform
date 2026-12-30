"""Mock examination time per question, set per subject.

Revision ID: 0049
Revises: 0048
"""

import sqlalchemy as sa
from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("exam_practice_settings", sa.Column("mock_seconds_per_question", sa.SmallInteger(),
                                                      server_default=sa.text("60"), nullable=False))
    op.create_check_constraint(op.f("ck_exam_practice_settings_mock_time_valid"), "exam_practice_settings",
                               "mock_seconds_per_question BETWEEN 15 AND 300")
    op.execute("UPDATE exam_practice_settings s SET mock_seconds_per_question = 40 FROM academic_examinations e "
               "JOIN academic_examination_bodies b ON b.id = e.body_id WHERE e.id = s.examination_id AND b.code = 'JAMB'")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_exam_practice_settings_mock_time_valid"), "exam_practice_settings", type_="check")
    op.drop_column("exam_practice_settings", "mock_seconds_per_question")
