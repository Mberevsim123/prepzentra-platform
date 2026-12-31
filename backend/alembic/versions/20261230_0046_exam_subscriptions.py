"""Paid exam subscriptions. A trigger ties every subscription to its own settled payment.

Revision ID: 0046
Revises: 0045
"""

import sqlalchemy as sa
from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('exam_subscription_orders',
    sa.Column('order_id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('plan_name_snapshot', sa.String(length=120), nullable=False),
    sa.Column('price_kobo', sa.BigInteger(), nullable=False),
    sa.Column('duration_days', sa.Integer(), nullable=False),
    sa.CheckConstraint('duration_days BETWEEN 1 AND 3650', name=op.f('ck_exam_subscription_orders_duration_valid')),
    sa.CheckConstraint('price_kobo > 0', name=op.f('ck_exam_subscription_orders_price_positive')),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_exam_subscription_orders_order_id_orders'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['plan_id'], ['exam_subscription_plans.id'], name=op.f('fk_exam_subscription_orders_plan_id_exam_subscription_plans'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('order_id', name=op.f('pk_exam_subscription_orders'))
    )
    op.create_index('ix_exam_subscription_orders_plan_id', 'exam_subscription_orders', ['plan_id'], unique=False)
    op.create_table('exam_subscriptions',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('order_id', sa.Uuid(), nullable=False),
    sa.Column('payment_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoke_reason', sa.String(length=200), nullable=True),
    sa.Column('reminder_handled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('expiry_handled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("(status = 'REVOKED') = (revoked_at IS NOT NULL)", name=op.f('ck_exam_subscriptions_revocation_consistent')),
    sa.CheckConstraint("status IN ('ACTIVE', 'REVOKED')", name=op.f('ck_exam_subscriptions_status_valid')),
    sa.CheckConstraint('ends_at > starts_at', name=op.f('ck_exam_subscriptions_period_valid')),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_exam_subscriptions_order_id_orders'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], name=op.f('fk_exam_subscriptions_payment_id_payments'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['plan_id'], ['exam_subscription_plans.id'], name=op.f('fk_exam_subscriptions_plan_id_exam_subscription_plans'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_exam_subscriptions_user_id_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_exam_subscriptions')),
    sa.UniqueConstraint('order_id', name=op.f('uq_exam_subscriptions_order_id')),
    sa.UniqueConstraint('payment_id', name=op.f('uq_exam_subscriptions_payment_id'))
    )
    op.create_index('ix_exam_subscriptions_expiry_due', 'exam_subscriptions', ['ends_at'], unique=False, postgresql_where=sa.text("status = 'ACTIVE' AND expiry_handled_at IS NULL"))
    op.create_index('ix_exam_subscriptions_user_ends', 'exam_subscriptions', ['user_id', 'ends_at'], unique=False)
    op.execute("""
        CREATE FUNCTION require_paid_exam_subscription() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF (NEW.user_id, NEW.plan_id, NEW.order_id, NEW.payment_id)
                   IS DISTINCT FROM (OLD.user_id, OLD.plan_id, OLD.order_id, OLD.payment_id) THEN
                    RAISE EXCEPTION 'an exam subscription cannot be moved to another user, plan, order or payment';
                END IF;
                RETURN NEW;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM payments p
                JOIN orders o ON o.id = p.order_id
                JOIN exam_subscription_orders l ON l.order_id = o.id
                WHERE p.id = NEW.payment_id AND o.id = NEW.order_id AND o.user_id = NEW.user_id
                  AND l.plan_id = NEW.plan_id AND o.sale_kind = 'EXAM_SUBSCRIPTION'
                  AND p.allocated AND p.status = 'SUCCEEDED' AND p.verified_at IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'an exam subscription needs its own verified payment';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("CREATE TRIGGER exam_subscriptions_paid BEFORE INSERT OR UPDATE ON exam_subscriptions "
               "FOR EACH ROW EXECUTE FUNCTION require_paid_exam_subscription()")


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM exam_subscription_orders)")).scalar():
        raise RuntimeError("Cannot downgrade: subscription orders exist.")
    op.drop_table("exam_subscriptions")
    op.drop_table("exam_subscription_orders")
    op.execute("DROP FUNCTION require_paid_exam_subscription()")
