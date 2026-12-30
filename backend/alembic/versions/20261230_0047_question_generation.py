"""Background question generation: session sizes, syllabus topics, job queue, and AI authors and checkers.

Going back is refused by the database while AI questions exist, because they have no staff author.

Revision ID: 0047
Revises: 0046
"""

import sqlalchemy as sa
from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('exam_practice_settings',
    sa.Column('examination_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('session_size', sa.SmallInteger(), nullable=False),
    sa.Column('bank_target', sa.Integer(), nullable=False),
    sa.Column('auto_generate', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('updated_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('bank_target BETWEEN session_size AND 5000', name=op.f('ck_exam_practice_settings_bank_target_valid')),
    sa.CheckConstraint('session_size BETWEEN 5 AND 100', name=op.f('ck_exam_practice_settings_session_size_valid')),
    sa.ForeignKeyConstraint(['examination_id', 'subject_id'], ['academic_examination_subjects.examination_id', 'academic_examination_subjects.subject_id'], name=op.f('fk_exam_practice_settings_examination_id_academic_examination_subjects'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_exam_practice_settings_updated_by_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('examination_id', 'subject_id', name=op.f('pk_exam_practice_settings'))
    )
    op.create_table('syllabus_references',
    sa.Column('examination_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.String(length=240), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=False),
    sa.Column('content', sa.Text(), nullable=True),
    sa.Column('content_hash', sa.String(length=64), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status <> 'READY' OR content_hash IS NOT NULL", name=op.f('ck_syllabus_references_ready_has_hash')),
    sa.CheckConstraint("status = 'PENDING' OR content IS NULL", name=op.f('ck_syllabus_references_content_removed')),
    sa.CheckConstraint("status IN ('PENDING', 'READY', 'FAILED')", name=op.f('ck_syllabus_references_status_valid')),
    sa.CheckConstraint('length(trim(title)) > 0', name=op.f('ck_syllabus_references_title_not_blank')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_syllabus_references_created_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['examination_id', 'subject_id'], ['academic_examination_subjects.examination_id', 'academic_examination_subjects.subject_id'], name=op.f('fk_syllabus_references_examination_id_academic_examination_subjects'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_syllabus_references'))
    )
    op.create_index('ix_syllabus_references_exam_subject', 'syllabus_references', ['examination_id', 'subject_id'], unique=False)
    op.create_table('exam_topics',
    sa.Column('examination_id', sa.Uuid(), nullable=False),
    sa.Column('topic_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('outline', sa.String(length=800), nullable=False),
    sa.Column('reference_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f('ck_exam_topics_status_valid')),
    sa.CheckConstraint('length(trim(outline)) > 0', name=op.f('ck_exam_topics_outline_not_blank')),
    sa.ForeignKeyConstraint(['examination_id', 'subject_id'], ['academic_examination_subjects.examination_id', 'academic_examination_subjects.subject_id'], name=op.f('fk_exam_topics_examination_id_academic_examination_subjects'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['reference_id'], ['syllabus_references.id'], name=op.f('fk_exam_topics_reference_id_syllabus_references'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['topic_id', 'subject_id'], ['academic_topics.id', 'academic_topics.subject_id'], name=op.f('fk_exam_topics_topic_id_academic_topics'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('examination_id', 'topic_id', name=op.f('pk_exam_topics'))
    )
    op.create_index('ix_exam_topics_subject_id', 'exam_topics', ['subject_id', 'examination_id'], unique=False)
    op.create_table('question_jobs',
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('examination_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('topic_id', sa.Uuid(), nullable=True),
    sa.Column('reference_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('requested', sa.SmallInteger(), nullable=False),
    sa.Column('drafted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('discarded', sa.SmallInteger(), nullable=False),
    sa.Column('published', sa.SmallInteger(), nullable=False),
    sa.Column('attempts', sa.SmallInteger(), nullable=False),
    sa.Column('runs', sa.Integer(), nullable=False),
    sa.Column('not_before', sa.DateTime(timezone=True), nullable=True),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cost_usd', sa.Numeric(precision=10, scale=6), nullable=False),
    sa.Column('error_code', sa.String(length=40), nullable=True),
    sa.Column('error_message', sa.String(length=300), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("(kind = 'RESEARCH' AND reference_id IS NOT NULL AND topic_id IS NULL) OR (kind = 'GENERATE' AND topic_id IS NOT NULL AND reference_id IS NULL)", name=op.f('ck_question_jobs_kind_valid')),
    sa.CheckConstraint("status <> 'RUNNING' OR lease_until IS NOT NULL", name=op.f('ck_question_jobs_running_has_lease')),
    sa.CheckConstraint("status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED')", name=op.f('ck_question_jobs_status_valid')),
    sa.CheckConstraint('requested BETWEEN 0 AND 20', name=op.f('ck_question_jobs_requested_valid')),
    sa.ForeignKeyConstraint(['examination_id', 'subject_id'], ['academic_examination_subjects.examination_id', 'academic_examination_subjects.subject_id'], name=op.f('fk_question_jobs_examination_id_academic_examination_subjects'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['examination_id', 'topic_id'], ['exam_topics.examination_id', 'exam_topics.topic_id'], name=op.f('fk_question_jobs_examination_id_exam_topics'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['reference_id'], ['syllabus_references.id'], name=op.f('fk_question_jobs_reference_id_syllabus_references'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question_jobs'))
    )
    op.create_index('ix_question_jobs_status_created', 'question_jobs', ['status', 'created_at'], unique=False)
    op.create_index('ix_question_jobs_topic_finished', 'question_jobs', ['examination_id', 'topic_id', 'finished_at'], unique=False)
    op.create_index('uq_question_jobs_active_reference', 'question_jobs', ['reference_id'], unique=True, postgresql_where=sa.text("kind = 'RESEARCH' AND status IN ('QUEUED', 'RUNNING')"))
    op.create_index('uq_question_jobs_active_topic', 'question_jobs', ['examination_id', 'topic_id'], unique=True, postgresql_where=sa.text("kind = 'GENERATE' AND status IN ('QUEUED', 'RUNNING')"))
    op.add_column('question_validations', sa.Column('method', sa.String(length=16), server_default=sa.text("'HUMAN'"), nullable=False))
    op.add_column('question_validations', sa.Column('ai_provider', sa.String(length=32), nullable=True))
    op.add_column('question_validations', sa.Column('ai_model', sa.String(length=80), nullable=True))
    op.add_column('question_validations', sa.Column('quality_ok', sa.Boolean(), nullable=True))
    op.alter_column('question_validations', 'validator_id',
               existing_type=sa.UUID(),
               nullable=True)
    op.alter_column('question_validations', 'chosen_option',
               existing_type=sa.VARCHAR(length=1),
               nullable=True)
    op.add_column('question_versions', sa.Column('ai_provider', sa.String(length=32), nullable=True))
    op.add_column('question_versions', sa.Column('ai_model', sa.String(length=80), nullable=True))
    op.alter_column('question_versions', 'created_by',
               existing_type=sa.UUID(),
               nullable=True)
    op.add_column('questions', sa.Column('generation_job_id', sa.Uuid(), nullable=True))
    op.alter_column('questions', 'created_by',
               existing_type=sa.UUID(),
               nullable=True)
    op.create_index('ix_questions_generation_job_id', 'questions', ['generation_job_id'], unique=False)
    op.create_foreign_key(op.f('fk_questions_generation_job_id_question_jobs'), 'questions', 'question_jobs', ['generation_job_id'], ['id'], ondelete='RESTRICT')
    op.drop_constraint(op.f("ck_question_validations_passed_consistent"), "question_validations", type_="check")
    op.create_check_constraint(op.f("ck_questions_author_valid"), "questions", "(created_with = 'AI' AND generation_job_id IS NOT NULL AND created_by IS NULL) OR (created_with = 'HUMAN' AND generation_job_id IS NULL AND created_by IS NOT NULL)")
    op.create_check_constraint(op.f("ck_question_versions_author_valid"), "question_versions", '(created_by IS NULL) = (ai_provider IS NOT NULL) AND (ai_provider IS NULL) = (ai_model IS NULL)')
    op.create_check_constraint(op.f("ck_question_validations_method_valid"), "question_validations", "(method = 'HUMAN' AND validator_id IS NOT NULL AND chosen_option IS NOT NULL AND ai_provider IS NULL AND ai_model IS NULL AND quality_ok IS NULL) OR (method = 'AI' AND validator_id IS NULL AND ai_provider IS NOT NULL AND ai_model IS NOT NULL AND quality_ok IS NOT NULL AND NOT owner_validated)")
    op.create_check_constraint(op.f("ck_question_validations_passed_consistent"), "question_validations", 'NOT passed OR (chosen_option IS NOT NULL AND single_answer AND explanation_correct AND quality_ok IS NOT FALSE)')
    op.execute("""
        CREATE FUNCTION require_independent_question_check() RETURNS trigger AS $$
        BEGIN
            IF NEW.method = 'AI' AND EXISTS (
                SELECT 1 FROM question_versions v WHERE v.id = NEW.version_id AND v.ai_provider = NEW.ai_provider
            ) THEN
                RAISE EXCEPTION 'An AI provider cannot check its own question';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("CREATE TRIGGER question_validations_independent BEFORE INSERT ON question_validations "
               "FOR EACH ROW EXECUTE FUNCTION require_independent_question_check()")


def downgrade() -> None:
    op.execute("DROP TRIGGER question_validations_independent ON question_validations")
    op.execute("DROP FUNCTION require_independent_question_check()")
    op.drop_constraint(op.f("ck_questions_author_valid"), "questions", type_="check")
    op.drop_constraint(op.f("ck_question_versions_author_valid"), "question_versions", type_="check")
    op.drop_constraint(op.f("ck_question_validations_method_valid"), "question_validations", type_="check")
    op.drop_constraint(op.f("ck_question_validations_passed_consistent"), "question_validations", type_="check")
    op.create_check_constraint(op.f("ck_question_validations_passed_consistent"), "question_validations",
                               "NOT passed OR (single_answer AND explanation_correct)")
    op.drop_constraint(op.f('fk_questions_generation_job_id_question_jobs'), 'questions', type_='foreignkey')
    op.drop_index('ix_questions_generation_job_id', table_name='questions')
    op.alter_column('questions', 'created_by',
               existing_type=sa.UUID(),
               nullable=False)
    op.drop_column('questions', 'generation_job_id')
    op.alter_column('question_versions', 'created_by',
               existing_type=sa.UUID(),
               nullable=False)
    op.drop_column('question_versions', 'ai_model')
    op.drop_column('question_versions', 'ai_provider')
    op.alter_column('question_validations', 'chosen_option',
               existing_type=sa.VARCHAR(length=1),
               nullable=False)
    op.alter_column('question_validations', 'validator_id',
               existing_type=sa.UUID(),
               nullable=False)
    op.drop_column('question_validations', 'quality_ok')
    op.drop_column('question_validations', 'ai_model')
    op.drop_column('question_validations', 'ai_provider')
    op.drop_column('question_validations', 'method')
    op.drop_index('uq_question_jobs_active_topic', table_name='question_jobs', postgresql_where=sa.text("kind = 'GENERATE' AND status IN ('QUEUED', 'RUNNING')"))
    op.drop_index('uq_question_jobs_active_reference', table_name='question_jobs', postgresql_where=sa.text("kind = 'RESEARCH' AND status IN ('QUEUED', 'RUNNING')"))
    op.drop_index('ix_question_jobs_topic_finished', table_name='question_jobs')
    op.drop_index('ix_question_jobs_status_created', table_name='question_jobs')
    op.drop_table('question_jobs')
    op.drop_index('ix_exam_topics_subject_id', table_name='exam_topics')
    op.drop_table('exam_topics')
    op.drop_index('ix_syllabus_references_exam_subject', table_name='syllabus_references')
    op.drop_table('syllabus_references')
    op.drop_table('exam_practice_settings')
