"""Hardening: invariants (CHECK), indexes, field encryption, user region/state_of_origin, product images.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-08

Data steps run BEFORE the constraints that depend on them:
* existing plaintext PII is encrypted in place (users.phone, notifications.recipient, support_requests.message /
  resolution) and legacy-format MFA secrets are re-encrypted with the keyring + AAD format;
* refunds.auto_approved is back-filled from the previous "auto-approved" decision note, so the maker-checker
  CHECK holds for historical rows;
* code/email case is normalised for the case CHECKs.
Encryption needs FIELD_ENCRYPTION_KEYS (or the legacy key) of the target environment, exactly as the application.
"""
from collections.abc import Callable

import sqlalchemy as sa
from alembic import op

from app.core.security import decrypt_field, encrypt_field, needs_reencryption

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

ENCRYPTED_COLUMNS: list[tuple[str, str, str]] = [  # (table, column, AAD context) — must match the models
    ("users", "phone", "users.phone"),
    ("notifications", "recipient", "notifications.recipient"),
    ("support_requests", "message", "support_requests.message"),
    ("support_requests", "resolution", "support_requests.resolution"),
]

CHECKS: list[tuple[str, str, str]] = [
    ('categories', 'ck_categories_status_valid', "status IN ('ACTIVE', 'ARCHIVED')"),
    ('categories', 'ck_categories_not_own_parent', 'parent_id IS NULL OR parent_id <> id'),
    ('financial_idempotency', 'ck_financial_idempotency_state_valid', "state IN ('IN_PROGRESS', 'COMPLETED', 'ERROR')"),
    ('outbox_events', 'ck_outbox_events_status_valid', "status IN ('PENDING', 'PROCESSING', 'DONE', 'FAILED')"),
    ('outbox_events', 'ck_outbox_events_attempts_non_negative', 'attempts >= 0'),
    ('users', 'ck_users_region_valid', "region IS NULL OR region IN ('NORTH_CENTRAL', 'NORTH_EAST', 'NORTH_WEST', 'SOUTH_EAST', 'SOUTH_SOUTH', 'SOUTH_WEST')"),
    ('users', 'ck_users_failed_logins_non_negative', 'failed_login_count >= 0'),
    ('users', 'ck_users_status_valid', "status IN ('PENDING_VERIFICATION', 'ACTIVE', 'SUSPENDED', 'DELETED')"),
    ('users', 'ck_users_email_lowercase', 'email = lower(email)'),
    ('webhook_events', 'ck_webhook_events_status_valid', "status IN ('RECEIVED', 'PROCESSED', 'IGNORED')"),
    ('carts', 'ck_carts_status_valid', "status IN ('ACTIVE', 'CHECKED_OUT')"),
    ('consent_records', 'ck_consent_records_purpose_valid', "purpose IN ('marketing_email', 'terms_and_privacy', 'analytics')"),
    ('content_revisions', 'ck_content_revisions_revision_positive', 'revision >= 1'),
    ('content_revisions', 'ck_content_revisions_entity_type_valid', "entity_type IN ('job', 'page')"),
    ('discounts', 'ck_discounts_max_redemptions_positive', 'max_redemptions IS NULL OR max_redemptions > 0'),
    ('discounts', 'ck_discounts_status_valid', "status IN ('ACTIVE', 'DISABLED')"),
    ('discounts', 'ck_discounts_code_uppercase', 'code = upper(code)'),
    ('discounts', 'ck_discounts_per_user_limit_positive', 'per_user_limit >= 1'),
    ('discounts', 'ck_discounts_min_subtotal_non_negative', 'min_subtotal_kobo >= 0'),
    ('discounts', 'ck_discounts_validity_window', 'ends_at IS NULL OR starts_at IS NULL OR ends_at > starts_at'),
    ('discounts', 'ck_discounts_max_discount_positive', 'max_discount_kobo IS NULL OR max_discount_kobo > 0'),
    ('jobs', 'ck_jobs_employment_type_valid', "employment_type IS NULL OR employment_type IN ('FULL_TIME', 'PART_TIME', 'CONTRACT', 'INTERNSHIP', 'NYSC', 'GRADUATE_TRAINEE', 'VOLUNTEER')"),
    ('jobs', 'ck_jobs_status_valid', "status IN ('DRAFT', 'SCHEDULED', 'PUBLISHED', 'EXPIRED', 'ARCHIVED')"),
    ('jobs', 'ck_jobs_application_url_https', "external_application_url IS NULL OR external_application_url LIKE 'https://%'"),
    ('jobs', 'ck_jobs_scheduled_has_time', "status <> 'SCHEDULED' OR publish_at IS NOT NULL"),
    ('notifications', 'ck_notifications_attempts_non_negative', 'attempts >= 0'),
    ('notifications', 'ck_notifications_category_valid', "category IN ('transactional', 'security', 'marketing', 'operational')"),
    ('notifications', 'ck_notifications_channel_valid', "channel IN ('email')"),
    ('notifications', 'ck_notifications_status_valid', "status IN ('PENDING', 'SENT', 'DELIVERED', 'FAILED', 'BOUNCED', 'COMPLAINED')"),
    ('pages', 'ck_pages_status_valid', "status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')"),
    ('products', 'ck_products_image_consistent', '(image_object_key IS NULL) = (image_content_type IS NULL)'),
    ('products', 'ck_products_exam_year_valid', 'exam_year IS NULL OR exam_year BETWEEN 1970 AND 2100'),
    ('products', 'ck_products_image_type_valid', "image_content_type IS NULL OR image_content_type IN ('image/png', 'image/jpeg', 'image/webp')"),
    ('products', 'ck_products_published_complete', "status <> 'PUBLISHED' OR (published_at IS NOT NULL AND current_file_id IS NOT NULL)"),
    ('products', 'ck_products_download_limit_valid', 'download_limit IS NULL OR download_limit BETWEEN 1 AND 100'),
    ('products', 'ck_products_status_valid', "status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')"),
    ('orders', 'ck_orders_paid_has_timestamp', "status <> 'PAID' OR paid_at IS NOT NULL"),
    ('orders', 'ck_orders_discount_reference_consistent', '(discount_id IS NULL) = (discount_kobo = 0)'),
    ('orders', 'ck_orders_status_valid', "status IN ('PENDING_PAYMENT', 'EXPIRED', 'CANCELLED', 'PAID', 'PARTIALLY_REFUNDED', 'REFUNDED')"),
    ('previews', 'ck_previews_page_range_complete', '(page_from IS NULL) = (page_to IS NULL)'),
    ('previews', 'ck_previews_status_valid', "status IN ('DRAFT', 'APPROVED')"),
    ('previews', 'ck_previews_page_range_valid', 'page_from IS NULL OR (page_from >= 1 AND page_to >= page_from)'),
    ('product_files', 'ck_product_files_status_valid', "status IN ('QUARANTINED', 'READY', 'REJECTED', 'PUBLISHED', 'SUPERSEDED')"),
    ('product_files', 'ck_product_files_publishable_is_clean', "status NOT IN ('READY','PUBLISHED') OR (scan_status = 'CLEAN' AND clean_object_key IS NOT NULL)"),
    ('product_files', 'ck_product_files_scan_status_valid', "scan_status IN ('PENDING', 'CLEAN', 'INFECTED', 'ERROR')"),
    ('product_files', 'ck_product_files_version_positive', 'version >= 1'),
    ('rights_records', 'ck_rights_records_licence_type_valid', "licence_type IN ('OWNED', 'LICENSED', 'PUBLIC_DOMAIN', 'AUTHOR_CONSENT')"),
    ('rights_records', 'ck_rights_records_status_valid', "status IN ('PENDING', 'APPROVED', 'REJECTED', 'REVOKED')"),
    ('discount_redemptions', 'ck_discount_redemptions_status_valid', "status IN ('RESERVED', 'CONSUMED', 'RELEASED')"),
    ('payments', 'ck_payments_settled_is_verified', "status NOT IN ('SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED') OR verified_at IS NOT NULL"),
    ('payments', 'ck_payments_attempt_positive', 'attempt_number >= 1'),
    ('payments', 'ck_payments_status_valid', "status IN ('CREATED', 'INITIALISING', 'PENDING', 'UNKNOWN', 'FAILED', 'EXPIRED', 'SUCCEEDED', 'PARTIALLY_REFUNDED', 'REFUNDED')"),
    ('payments', 'ck_payments_allocated_is_settled', "NOT allocated OR status IN ('SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED')"),
    ('support_requests', 'ck_support_requests_category_valid', "category IN ('general', 'payment', 'download', 'data_request', 'account')"),
    ('support_requests', 'ck_support_requests_status_valid', "status IN ('OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED')"),
    ('entitlements', 'ck_entitlements_ready_has_object', "watermark_status <> 'READY' OR watermarked_object_key IS NOT NULL"),
    ('entitlements', 'ck_entitlements_watermark_status_valid', "watermark_status IN ('PENDING', 'READY')"),
    ('entitlements', 'ck_entitlements_revocation_consistent', "(status = 'REVOKED') = (revoked_at IS NOT NULL)"),
    ('entitlements', 'ck_entitlements_status_valid', "status IN ('ACTIVE', 'REVOKED')"),
    ('receipts', 'ck_receipts_generated_complete', "generation_status <> 'GENERATED' OR (object_key IS NOT NULL AND checksum IS NOT NULL AND generated_at IS NOT NULL)"),
    ('receipts', 'ck_receipts_amount_positive', 'amount_kobo > 0'),
    ('receipts', 'ck_receipts_currency_upper', 'currency = upper(currency)'),
    ('receipts', 'ck_receipts_generation_status_valid', "generation_status IN ('PENDING', 'GENERATED', 'FAILED')"),
    ('receipts', 'ck_receipts_attempts_non_negative', 'generation_attempts >= 0'),
    ('reconciliation_cases', 'ck_reconciliation_cases_status_valid', "status IN ('OPEN', 'RESOLVED')"),
    ('reconciliation_cases', 'ck_reconciliation_cases_resolution_complete', "status <> 'RESOLVED' OR (resolved_by IS NOT NULL AND resolved_at IS NOT NULL)"),
    ('refunds', 'ck_refunds_completed_has_timestamp', "status <> 'COMPLETED' OR completed_at IS NOT NULL"),
    ('refunds', 'ck_refunds_maker_checker', 'approved_by IS NULL OR approved_by <> requested_by OR auto_approved'),
    ('refunds', 'ck_refunds_status_valid', "status IN ('PENDING_APPROVAL', 'PROCESSING', 'COMPLETED', 'FAILED', 'REJECTED')"),
    ('download_events', 'ck_download_events_event_valid', "event IN ('GRANT_ISSUED', 'REDEEMED', 'DENIED', 'GRANT_EXPIRED')"),
]


def _rewrite(table: str, column: str, fn: Callable[[str], str | None]) -> None:
    """Apply `fn` to every non-null value of table.column in batches (None = leave unchanged)."""
    conn = op.get_bind()
    # Identifiers come from the constants above, never from input; values are bound parameters.
    rows = conn.execute(sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")).all()  # noqa: S608
    stmt = sa.text(f"UPDATE {table} SET {column} = :v WHERE id = :id")  # noqa: S608
    batch = [{"id": rid, "v": new} for rid, value in rows if (new := fn(value)) is not None]
    for i in range(0, len(batch), 500):
        conn.execute(stmt, batch[i:i + 500])


def _encrypt_plaintext(context: str) -> Callable[[str], str | None]:
    return lambda v: None if v.startswith("enc:") else encrypt_field(v, context)


def _decrypt(context: str) -> Callable[[str], str | None]:
    return lambda v: decrypt_field(v, context) if v.startswith("enc:") else None


def upgrade() -> None:
    # ---- columns, indexes, FKs (autogenerated, reviewed)
    op.create_index('ix_audit_events_timestamp', 'audit_events', ['timestamp'], unique=False)
    op.create_index('ix_categories_parent_id', 'categories', ['parent_id'], unique=False)
    op.create_index('uq_categories_parent_name', 'categories', [sa.literal_column("coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid)"), sa.literal_column('lower(name)')], unique=True)
    op.drop_index(op.f('ix_consent_records_user_id'), table_name='consent_records')
    op.create_index('ix_consent_records_user_purpose_time', 'consent_records', ['user_id', 'purpose', 'created_at'], unique=False)
    op.drop_index(op.f('ix_content_revisions_entity_id'), table_name='content_revisions')
    op.drop_index(op.f('ix_discount_redemptions_discount_id'), table_name='discount_redemptions')
    op.create_index('ix_discount_redemptions_usage', 'discount_redemptions', ['discount_id', 'user_id', 'status'], unique=False)
    op.create_index('ix_download_events_created_at', 'download_events', ['created_at'], unique=False)
    op.create_index('ix_download_events_grant_id', 'download_events', ['grant_id'], unique=False)
    op.create_index('ix_download_grants_open', 'download_grants', ['expires_at'], unique=False, postgresql_where='used_at IS NULL')
    op.create_index('ix_download_grants_user_id', 'download_grants', ['user_id'], unique=False)
    op.create_index('uq_employers_name', 'employers', [sa.literal_column('lower(name)')], unique=True)
    op.create_index('ix_entitlements_user_created', 'entitlements', ['user_id', 'created_at'], unique=False)
    op.create_index('uq_institutions_name', 'institutions', [sa.literal_column('lower(name)')], unique=True)
    op.create_index('uq_job_categories_name', 'job_categories', [sa.literal_column('lower(name)')], unique=True)
    op.create_index('ix_jobs_created_at', 'jobs', ['created_at'], unique=False)
    op.create_index('ix_jobs_state_lower', 'jobs', [sa.literal_column('lower(state)')], unique=False)
    op.create_index('ix_notifications_status_created', 'notifications', ['status', 'created_at'], unique=False)
    op.drop_index(op.f('ix_order_items_order_id'), table_name='order_items')
    op.drop_index(op.f('ix_orders_user_id'), table_name='orders')
    op.create_index('ix_orders_created_at', 'orders', ['created_at'], unique=False)
    op.create_index('ix_orders_user_created', 'orders', ['user_id', 'created_at'], unique=False)
    op.create_index('ix_outbox_status_created', 'outbox_events', ['status', 'created_at'], unique=False)
    op.create_index('ix_pages_updated_at', 'pages', ['updated_at'], unique=False)
    op.drop_index(op.f('ix_payments_user_id'), table_name='payments')
    op.create_index('ix_payments_allocated_verified', 'payments', ['verified_at'], unique=False, postgresql_where='allocated')
    op.create_index('ix_payments_created_at', 'payments', ['created_at'], unique=False)
    op.create_index('ix_payments_user_created', 'payments', ['user_id', 'created_at'], unique=False)
    op.add_column('products', sa.Column('image_object_key', sa.String(length=400), nullable=True))
    op.add_column('products', sa.Column('image_content_type', sa.String(length=32), nullable=True))
    op.add_column('products', sa.Column('image_sha256', sa.String(length=64), nullable=True))
    op.create_index('ix_products_created_at', 'products', ['created_at'], unique=False)
    op.create_index('ix_products_exam_type_lower', 'products', [sa.literal_column('lower(exam_type)')], unique=False)
    op.drop_index(op.f('ix_receipts_user_id'), table_name='receipts')
    op.create_index('ix_receipts_user_issued', 'receipts', ['user_id', 'issued_at'], unique=False)
    op.create_index('ix_recon_provider_reference', 'reconciliation_cases', ['provider_reference'], unique=False)
    op.create_index('ix_recon_status_created', 'reconciliation_cases', ['status', 'created_at'], unique=False)
    op.add_column('refunds', sa.Column('auto_approved', sa.Boolean(), server_default='false', nullable=False))
    op.create_index('ix_refunds_created_at', 'refunds', ['created_at'], unique=False)
    op.drop_index(op.f('ix_rights_records_product_id'), table_name='rights_records')
    op.create_index('ix_rights_records_product_status', 'rights_records', ['product_id', 'status'], unique=False)
    op.create_index('ix_sessions_expires_at', 'sessions', ['expires_at'], unique=False)
    op.drop_index(op.f('ix_support_requests_user_id'), table_name='support_requests')
    op.create_index(op.f('ix_support_requests_order_id'), 'support_requests', ['order_id'], unique=False)
    op.create_index('ix_support_requests_status_created', 'support_requests', ['status', 'created_at'], unique=False)
    op.create_index('ix_support_requests_user_created', 'support_requests', ['user_id', 'created_at'], unique=False)
    # Orphaned order references (no FK existed before) must be cleared before the FK can be added.
    op.execute("UPDATE support_requests s SET order_id = NULL WHERE order_id IS NOT NULL "
               "AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.id = s.order_id)")
    op.create_foreign_key(op.f('fk_support_requests_order_id_orders'), 'support_requests', 'orders', ['order_id'], ['id'], ondelete='SET NULL')
    op.add_column('users', sa.Column('state_of_origin', sa.Text(), nullable=True))
    op.add_column('users', sa.Column('region', sa.String(length=16), nullable=True))
    op.create_index('ix_users_created_at', 'users', ['created_at'], unique=False)
    op.create_index('ix_users_region', 'users', ['region'], unique=False)

    # ---- column type changes for ciphertext (base64 envelopes exceed the old VARCHAR lengths)
    op.alter_column('users', 'phone', existing_type=sa.VARCHAR(length=32), type_=sa.Text(), existing_nullable=True)
    op.alter_column('notifications', 'recipient', existing_type=sa.VARCHAR(length=320), type_=sa.Text(),
                    existing_nullable=False)

    # ---- data: encrypt plaintext PII, upgrade legacy MFA ciphertext to keyring + AAD
    for table, column, context in ENCRYPTED_COLUMNS:
        _rewrite(table, column, _encrypt_plaintext(context))
    _rewrite("mfa_factors", "secret_encrypted",
             lambda v: encrypt_field(decrypt_field(v, "mfa_factors.secret"), "mfa_factors.secret")
             if needs_reencryption(v) else None)

    # ---- data: make historical rows satisfy the new invariants
    op.execute("UPDATE refunds SET auto_approved = true WHERE approved_by = requested_by "
               "AND decision_note LIKE 'auto-approved%'")
    op.execute("UPDATE discounts SET code = upper(code) WHERE code <> upper(code)")
    op.execute("UPDATE users SET email = lower(email) WHERE email <> lower(email)")

    # ---- invariants
    for table, name, sqltext in CHECKS:
        op.create_check_constraint(op.f(name), table, sqltext)  # names are final (convention applied)


def downgrade() -> None:
    for table, name, _ in reversed(CHECKS):
        op.drop_constraint(op.f(name), table, type_="check")
    for table, column, context in ENCRYPTED_COLUMNS:
        _rewrite(table, column, _decrypt(context))
    op.alter_column('notifications', 'recipient', existing_type=sa.Text(), type_=sa.VARCHAR(length=320),
                    existing_nullable=False)
    op.alter_column('users', 'phone', existing_type=sa.Text(), type_=sa.VARCHAR(length=32), existing_nullable=True)
    op.drop_index('ix_users_region', table_name='users')
    op.drop_index('ix_users_created_at', table_name='users')
    op.drop_column('users', 'region')
    op.drop_column('users', 'state_of_origin')
    op.drop_constraint(op.f('fk_support_requests_order_id_orders'), 'support_requests', type_='foreignkey')
    op.drop_index('ix_support_requests_user_created', table_name='support_requests')
    op.drop_index('ix_support_requests_status_created', table_name='support_requests')
    op.drop_index(op.f('ix_support_requests_order_id'), table_name='support_requests')
    op.create_index(op.f('ix_support_requests_user_id'), 'support_requests', ['user_id'], unique=False)
    op.drop_index('ix_sessions_expires_at', table_name='sessions')
    op.drop_index('ix_rights_records_product_status', table_name='rights_records')
    op.create_index(op.f('ix_rights_records_product_id'), 'rights_records', ['product_id'], unique=False)
    op.drop_index('ix_refunds_created_at', table_name='refunds')
    op.drop_column('refunds', 'auto_approved')
    op.drop_index('ix_recon_status_created', table_name='reconciliation_cases')
    op.drop_index('ix_recon_provider_reference', table_name='reconciliation_cases')
    op.drop_index('ix_receipts_user_issued', table_name='receipts')
    op.create_index(op.f('ix_receipts_user_id'), 'receipts', ['user_id'], unique=False)
    op.drop_index('ix_products_exam_type_lower', table_name='products')
    op.drop_index('ix_products_created_at', table_name='products')
    op.drop_column('products', 'image_sha256')
    op.drop_column('products', 'image_content_type')
    op.drop_column('products', 'image_object_key')
    op.drop_index('ix_payments_user_created', table_name='payments')
    op.drop_index('ix_payments_created_at', table_name='payments')
    op.drop_index('ix_payments_allocated_verified', table_name='payments', postgresql_where='allocated')
    op.create_index(op.f('ix_payments_user_id'), 'payments', ['user_id'], unique=False)
    op.drop_index('ix_pages_updated_at', table_name='pages')
    op.drop_index('ix_outbox_status_created', table_name='outbox_events')
    op.drop_index('ix_orders_user_created', table_name='orders')
    op.drop_index('ix_orders_created_at', table_name='orders')
    op.create_index(op.f('ix_orders_user_id'), 'orders', ['user_id'], unique=False)
    op.create_index(op.f('ix_order_items_order_id'), 'order_items', ['order_id'], unique=False)
    op.drop_index('ix_notifications_status_created', table_name='notifications')
    op.drop_index('ix_jobs_state_lower', table_name='jobs')
    op.drop_index('ix_jobs_created_at', table_name='jobs')
    op.drop_index('uq_job_categories_name', table_name='job_categories')
    op.drop_index('uq_institutions_name', table_name='institutions')
    op.drop_index('ix_entitlements_user_created', table_name='entitlements')
    op.drop_index('uq_employers_name', table_name='employers')
    op.drop_index('ix_download_grants_user_id', table_name='download_grants')
    op.drop_index('ix_download_grants_open', table_name='download_grants', postgresql_where='used_at IS NULL')
    op.drop_index('ix_download_events_grant_id', table_name='download_events')
    op.drop_index('ix_download_events_created_at', table_name='download_events')
    op.drop_index('ix_discount_redemptions_usage', table_name='discount_redemptions')
    op.create_index(op.f('ix_discount_redemptions_discount_id'), 'discount_redemptions', ['discount_id'], unique=False)
    op.create_index(op.f('ix_content_revisions_entity_id'), 'content_revisions', ['entity_id'], unique=False)
    op.drop_index('ix_consent_records_user_purpose_time', table_name='consent_records')
    op.create_index(op.f('ix_consent_records_user_id'), 'consent_records', ['user_id'], unique=False)
    op.drop_index('uq_categories_parent_name', table_name='categories')
    op.drop_index('ix_categories_parent_id', table_name='categories')
    op.drop_index('ix_audit_events_timestamp', table_name='audit_events')
