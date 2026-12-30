"""Question bank: papers, sources and licences, questions, append-only versions and answer checks.

Revision ID: 0045
Revises: 0044
"""

import sqlalchemy as sa
from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

APPEND_ONLY = ("question_versions", "question_validations")


def upgrade() -> None:
    op.add_column('academic_examination_subjects', sa.Column('display_name', sa.String(length=200), nullable=True))
    op.create_unique_constraint(op.f('uq_academic_topics_id_subject_id'), 'academic_topics', ['id', 'subject_id'])
    op.create_check_constraint(op.f('ck_academic_examination_subjects_display_name_not_blank'),
                               'academic_examination_subjects', 'length(trim(display_name)) > 0')
    op.create_table('question_sources',
    sa.Column('title', sa.String(length=240), nullable=False),
    sa.Column('rights_holder', sa.String(length=200), nullable=False),
    sa.Column('licence', sa.String(length=32), nullable=False),
    sa.Column('source_url', sa.String(length=500), nullable=True),
    sa.Column('attribution', sa.String(length=500), nullable=True),
    sa.Column('evidence_reference', sa.String(length=240), nullable=True),
    sa.Column('valid_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('reviewed_by', sa.Uuid(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('owner_approved', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("(licence = 'PREPZENTRA-ORIGINAL') OR (licence = 'WRITTEN-PERMISSION' AND evidence_reference IS NOT NULL) OR (licence NOT IN ('PREPZENTRA-ORIGINAL', 'WRITTEN-PERMISSION') AND source_url IS NOT NULL AND attribution IS NOT NULL)", name=op.f('ck_question_sources_licence_evidence')),
    sa.CheckConstraint("(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND NOT owner_approved) OR (status IN ('APPROVED', 'WITHDRAWN') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND (reviewed_by <> created_by) <> owner_approved)", name=op.f('ck_question_sources_review_valid')),
    sa.CheckConstraint("licence IN ('CC0-1.0', 'CC-BY-3.0', 'CC-BY-4.0', 'CC-BY-SA-3.0', 'CC-BY-SA-4.0', 'PUBLIC-DOMAIN', 'WRITTEN-PERMISSION', 'PREPZENTRA-ORIGINAL')", name=op.f('ck_question_sources_licence_valid')),
    sa.CheckConstraint("status IN ('DRAFT', 'APPROVED', 'WITHDRAWN')", name=op.f('ck_question_sources_status_valid')),
    sa.CheckConstraint('length(trim(rights_holder)) > 0', name=op.f('ck_question_sources_holder_not_blank')),
    sa.CheckConstraint('length(trim(title)) > 0', name=op.f('ck_question_sources_title_not_blank')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_question_sources_created_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], name=op.f('fk_question_sources_reviewed_by_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question_sources'))
    )
    op.create_table('exam_papers',
    sa.Column('examination_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('year', sa.SmallInteger(), nullable=False),
    sa.Column('sitting', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("sitting ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f('ck_exam_papers_sitting_format')),
    sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f('ck_exam_papers_status_valid')),
    sa.CheckConstraint('year BETWEEN 1950 AND 2100', name=op.f('ck_exam_papers_year_valid')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_exam_papers_created_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['examination_id', 'subject_id'], ['academic_examination_subjects.examination_id', 'academic_examination_subjects.subject_id'], name=op.f('fk_exam_papers_examination_id_academic_examination_subjects'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_exam_papers')),
    sa.UniqueConstraint('examination_id', 'subject_id', 'year', 'sitting', name=op.f('uq_exam_papers_examination_id_subject_id_year_sitting')),
    sa.UniqueConstraint('id', 'examination_id', 'subject_id', name=op.f('uq_exam_papers_id_examination_id_subject_id'))
    )
    op.create_table('questions',
    sa.Column('examination_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('topic_id', sa.Uuid(), nullable=False),
    sa.Column('subtopic_id', sa.Uuid(), nullable=True),
    sa.Column('origin', sa.String(length=16), nullable=False),
    sa.Column('created_with', sa.String(length=16), nullable=False),
    sa.Column('paper_id', sa.Uuid(), nullable=True),
    sa.Column('paper_number', sa.SmallInteger(), nullable=True),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('published_version_id', sa.Uuid(), nullable=True),
    sa.Column('published_validation_id', sa.Uuid(), nullable=True),
    sa.Column('published_passed', sa.Boolean(), nullable=True),
    sa.Column('published_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("(origin = 'PAST' AND paper_id IS NOT NULL AND paper_number IS NOT NULL AND created_with = 'HUMAN') OR (origin = 'PRACTICE' AND paper_id IS NULL AND paper_number IS NULL)", name=op.f('ck_questions_origin_consistent')),
    sa.CheckConstraint("(status = 'PUBLISHED' AND published_version_id IS NOT NULL AND published_validation_id IS NOT NULL AND published_passed IS NOT NULL AND published_passed AND published_fingerprint IS NOT NULL) OR (status <> 'PUBLISHED' AND published_version_id IS NULL AND published_validation_id IS NULL AND published_passed IS NULL AND published_fingerprint IS NULL)", name=op.f('ck_questions_publication_valid')),
    sa.CheckConstraint("created_with IN ('HUMAN', 'AI')", name=op.f('ck_questions_created_with_valid')),
    sa.CheckConstraint("origin IN ('PAST', 'PRACTICE')", name=op.f('ck_questions_origin_valid')),
    sa.CheckConstraint("status IN ('DRAFT', 'PUBLISHED', 'WITHDRAWN')", name=op.f('ck_questions_status_valid')),
    sa.CheckConstraint('paper_number BETWEEN 1 AND 500', name=op.f('ck_questions_paper_number_valid')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_questions_created_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['examination_id', 'subject_id'], ['academic_examination_subjects.examination_id', 'academic_examination_subjects.subject_id'], name=op.f('fk_questions_examination_id_academic_examination_subjects'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['paper_id', 'examination_id', 'subject_id'], ['exam_papers.id', 'exam_papers.examination_id', 'exam_papers.subject_id'], name=op.f('fk_questions_paper_id_exam_papers'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_id'], ['question_sources.id'], name=op.f('fk_questions_source_id_question_sources'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['subtopic_id', 'topic_id'], ['academic_subtopics.id', 'academic_subtopics.topic_id'], name=op.f('fk_questions_subtopic_id_academic_subtopics'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['topic_id', 'subject_id'], ['academic_topics.id', 'academic_topics.subject_id'], name=op.f('fk_questions_topic_id_academic_topics'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_questions')),
    sa.UniqueConstraint('paper_id', 'paper_number', name=op.f('uq_questions_paper_id_paper_number'))
    )
    op.create_index('ix_questions_selection', 'questions', ['examination_id', 'subject_id', 'topic_id', 'status'], unique=False)
    op.create_index('ix_questions_source_id', 'questions', ['source_id'], unique=False)
    op.create_index('uq_questions_practice_fingerprint', 'questions', ['examination_id', 'subject_id', 'published_fingerprint'], unique=True, postgresql_where=sa.text("origin = 'PRACTICE'"))
    op.create_table('question_versions',
    sa.Column('question_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('passage', sa.Text(), nullable=True),
    sa.Column('stem', sa.Text(), nullable=False),
    sa.Column('option_a', sa.String(length=1000), nullable=False),
    sa.Column('option_b', sa.String(length=1000), nullable=False),
    sa.Column('option_c', sa.String(length=1000), nullable=False),
    sa.Column('option_d', sa.String(length=1000), nullable=False),
    sa.Column('option_e', sa.String(length=1000), nullable=True),
    sa.Column('correct_option', sa.String(length=1), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.Column('difficulty', sa.String(length=16), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("correct_option IN ('A', 'B', 'C', 'D') OR (correct_option = 'E' AND option_e IS NOT NULL)", name=op.f('ck_question_versions_correct_option_valid')),
    sa.CheckConstraint("difficulty IN ('EASY', 'MEDIUM', 'HARD')", name=op.f('ck_question_versions_difficulty_valid')),
    sa.CheckConstraint('length(trim(stem)) > 0 AND length(trim(explanation)) > 0 AND length(trim(option_a)) > 0 AND length(trim(option_b)) > 0 AND length(trim(option_c)) > 0 AND length(trim(option_d)) > 0 AND length(trim(option_e)) > 0', name=op.f('ck_question_versions_text_not_blank')),
    sa.CheckConstraint('number >= 1', name=op.f('ck_question_versions_number_valid')),
    sa.CheckConstraint('trim(option_a) <> trim(option_b) AND trim(option_a) <> trim(option_c) AND trim(option_a) <> trim(option_d) AND trim(option_a) <> trim(option_e) AND trim(option_b) <> trim(option_c) AND trim(option_b) <> trim(option_d) AND trim(option_b) <> trim(option_e) AND trim(option_c) <> trim(option_d) AND trim(option_c) <> trim(option_e) AND trim(option_d) <> trim(option_e)', name=op.f('ck_question_versions_options_distinct')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_question_versions_created_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], name=op.f('fk_question_versions_question_id_questions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question_versions')),
    sa.UniqueConstraint('id', 'question_id', name=op.f('uq_question_versions_id_question_id')),
    sa.UniqueConstraint('question_id', 'number', name=op.f('uq_question_versions_question_id_number'))
    )
    op.create_table('question_validations',
    sa.Column('version_id', sa.Uuid(), nullable=False),
    sa.Column('validator_id', sa.Uuid(), nullable=False),
    sa.Column('chosen_option', sa.String(length=1), nullable=False),
    sa.Column('single_answer', sa.Boolean(), nullable=False),
    sa.Column('explanation_correct', sa.Boolean(), nullable=False),
    sa.Column('passed', sa.Boolean(), nullable=False),
    sa.Column('owner_validated', sa.Boolean(), nullable=False),
    sa.Column('notes', sa.String(length=1000), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("chosen_option IN ('A', 'B', 'C', 'D', 'E')", name=op.f('ck_question_validations_chosen_option_valid')),
    sa.CheckConstraint('NOT passed OR (single_answer AND explanation_correct)', name=op.f('ck_question_validations_passed_consistent')),
    sa.ForeignKeyConstraint(['validator_id'], ['users.id'], name=op.f('fk_question_validations_validator_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['version_id'], ['question_versions.id'], name=op.f('fk_question_validations_version_id_question_versions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question_validations')),
    sa.UniqueConstraint('id', 'version_id', 'passed', name=op.f('uq_question_validations_id_version_id_passed'))
    )
    op.create_index('ix_question_validations_version_created', 'question_validations', ['version_id', 'created_at'], unique=False)
    op.create_foreign_key('fk_questions_published_version', 'questions', 'question_versions',
                          ['published_version_id', 'id'], ['id', 'question_id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_questions_published_validation', 'questions', 'question_validations',
                          ['published_validation_id', 'published_version_id', 'published_passed'],
                          ['id', 'version_id', 'passed'], ondelete='RESTRICT')
    op.execute("""
        CREATE FUNCTION prevent_question_history_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
    """)
    for table in APPEND_ONLY:
        op.execute(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION prevent_question_history_mutation()")


def downgrade() -> None:
    op.drop_constraint('fk_questions_published_validation', 'questions', type_='foreignkey')
    op.drop_constraint('fk_questions_published_version', 'questions', type_='foreignkey')
    for table in ('question_validations', 'question_versions', 'questions', 'exam_papers', 'question_sources'):
        op.drop_table(table)
    op.execute("DROP FUNCTION prevent_question_history_mutation()")
    op.drop_constraint(op.f('uq_academic_topics_id_subject_id'), 'academic_topics', type_='unique')
    op.drop_column('academic_examination_subjects', 'display_name')
