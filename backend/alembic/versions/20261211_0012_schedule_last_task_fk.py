"""Agent schedules: foreign key from last_task_id to agent_tasks (the model declared it; no migration created it).

Dangling references are cleared first so the constraint can be added on any existing database.

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE agent_schedules s SET last_task_id = NULL "
               "WHERE last_task_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM agent_tasks t WHERE t.id = s.last_task_id)")
    op.create_foreign_key("fk_agent_schedules_last_task_id_agent_tasks", "agent_schedules", "agent_tasks",
                          ["last_task_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_agent_schedules_last_task_id_agent_tasks", "agent_schedules", type_="foreignkey")
