"""Practice sessions with their fixed questions and answers, bookmarks and question reports.

Revision ID: 0048
Revises: 0047
"""

import sqlalchemy as sa
from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('practice_sessions',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('examination_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('mode', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('total', sa.SmallInteger(), nullable=False),
    sa.Column('deadline_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('score', sa.SmallInteger(), nullable=True),
    sa.Column('answered', sa.SmallInteger(), nullable=True),
    sa.Column('marked_out_of', sa.SmallInteger(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("(mode = 'MOCK') = (deadline_at IS NOT NULL)", name=op.f('ck_practice_sessions_mock_has_deadline')),
    sa.CheckConstraint("(status = 'ACTIVE' AND finished_at IS NULL AND score IS NULL AND answered IS NULL AND marked_out_of IS NULL) OR (status = 'COMPLETED' AND finished_at IS NOT NULL AND score BETWEEN 0 AND answered AND answered <= marked_out_of AND marked_out_of <= total)", name=op.f('ck_practice_sessions_result_valid')),
    sa.CheckConstraint("mode IN ('LEARNING', 'MOCK')", name=op.f('ck_practice_sessions_mode_valid')),
    sa.CheckConstraint("status IN ('ACTIVE', 'COMPLETED')", name=op.f('ck_practice_sessions_status_valid')),
    sa.CheckConstraint('total BETWEEN 1 AND 200', name=op.f('ck_practice_sessions_total_valid')),
    sa.ForeignKeyConstraint(['examination_id', 'subject_id'], ['academic_examination_subjects.examination_id', 'academic_examination_subjects.subject_id'], name=op.f('fk_practice_sessions_examination_id_academic_examination_subjects'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_practice_sessions_user_id_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_practice_sessions'))
    )
    op.create_index('ix_practice_sessions_user_created', 'practice_sessions', ['user_id', 'created_at'], unique=False)
    op.create_index('uq_practice_sessions_active', 'practice_sessions', ['user_id', 'examination_id', 'subject_id'], unique=True, postgresql_where=sa.text("status = 'ACTIVE'"))
    op.create_table('practice_bookmarks',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('question_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], name=op.f('fk_practice_bookmarks_question_id_questions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_practice_bookmarks_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'question_id', name=op.f('pk_practice_bookmarks'))
    )
    op.create_index('ix_practice_bookmarks_question_id', 'practice_bookmarks', ['question_id'], unique=False)
    op.create_table('practice_items',
    sa.Column('session_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.SmallInteger(), nullable=False),
    sa.Column('question_id', sa.Uuid(), nullable=False),
    sa.Column('version_id', sa.Uuid(), nullable=False),
    sa.Column('option_order', sa.String(length=5), nullable=False),
    sa.Column('chosen_option', sa.String(length=1), nullable=True),
    sa.Column('is_correct', sa.Boolean(), nullable=True),
    sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("option_order ~ '^[A-E]{4,5}$'", name=op.f('ck_practice_items_option_order_valid')),
    sa.CheckConstraint('(chosen_option IS NULL) = (answered_at IS NULL) AND (chosen_option IS NULL) = (is_correct IS NULL)', name=op.f('ck_practice_items_answer_valid')),
    sa.CheckConstraint('position(chosen_option in option_order) > 0', name=op.f('ck_practice_items_chosen_option_valid')),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], name=op.f('fk_practice_items_question_id_questions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['session_id'], ['practice_sessions.id'], name=op.f('fk_practice_items_session_id_practice_sessions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['version_id', 'question_id'], ['question_versions.id', 'question_versions.question_id'], name=op.f('fk_practice_items_version_id_question_versions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('session_id', 'position', name=op.f('pk_practice_items')),
    sa.UniqueConstraint('session_id', 'question_id', name=op.f('uq_practice_items_session_id_question_id'))
    )
    op.create_index('ix_practice_items_question_id', 'practice_items', ['question_id'], unique=False)
    op.create_table('question_reports',
    sa.Column('question_id', sa.Uuid(), nullable=False),
    sa.Column('version_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('reason', sa.String(length=24), nullable=False),
    sa.Column('details', sa.String(length=1000), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('resolved_by', sa.Uuid(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolution_note', sa.String(length=500), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("(status = 'OPEN') = (resolved_by IS NULL) AND (status = 'OPEN') = (resolved_at IS NULL)", name=op.f('ck_question_reports_resolution_valid')),
    sa.CheckConstraint("reason IN ('WRONG_ANSWER', 'WRONG_EXPLANATION', 'UNCLEAR', 'OFF_SYLLABUS', 'OTHER')", name=op.f('ck_question_reports_reason_valid')),
    sa.CheckConstraint("status IN ('OPEN', 'UPHELD', 'DISMISSED')", name=op.f('ck_question_reports_status_valid')),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], name=op.f('fk_question_reports_question_id_questions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['resolved_by'], ['users.id'], name=op.f('fk_question_reports_resolved_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_question_reports_user_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['version_id', 'question_id'], ['question_versions.id', 'question_versions.question_id'], name=op.f('fk_question_reports_version_id_question_versions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question_reports'))
    )
    op.create_index('ix_question_reports_question_id', 'question_reports', ['question_id'], unique=False)
    op.create_index('ix_question_reports_status_created', 'question_reports', ['status', 'created_at'], unique=False)
    op.create_index('uq_question_reports_open', 'question_reports', ['user_id', 'question_id'], unique=True, postgresql_where=sa.text("status = 'OPEN'"))


def downgrade() -> None:
    op.drop_index('uq_question_reports_open', table_name='question_reports', postgresql_where=sa.text("status = 'OPEN'"))
    op.drop_index('ix_question_reports_status_created', table_name='question_reports')
    op.drop_index('ix_question_reports_question_id', table_name='question_reports')
    op.drop_table('question_reports')
    op.drop_index('ix_practice_items_question_id', table_name='practice_items')
    op.drop_table('practice_items')
    op.drop_index('ix_practice_bookmarks_question_id', table_name='practice_bookmarks')
    op.drop_table('practice_bookmarks')
    op.drop_index('uq_practice_sessions_active', table_name='practice_sessions', postgresql_where=sa.text("status = 'ACTIVE'"))
    op.drop_index('ix_practice_sessions_user_created', table_name='practice_sessions')
    op.drop_table('practice_sessions')
