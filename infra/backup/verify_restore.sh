#!/usr/bin/env bash
# Restoration drill (plan §18.2, Sprint 6): back up SOURCE, restore into a scratch DB, compare row counts and
# financial totals, and confirm immutability triggers survived. Exit non-zero on any mismatch.
# Usage: SOURCE_DATABASE_URL=... SCRATCH_DATABASE_URL=... infra/backup/verify_restore.sh
set -euo pipefail
: "${SOURCE_DATABASE_URL:?}"; : "${SCRATCH_DATABASE_URL:?}"
HERE="$(cd "$(dirname "$0")" && pwd)"
export BACKUP_DIR="$(mktemp -d)"
DUMP="$(DATABASE_URL="${SOURCE_DATABASE_URL}" "${HERE}/backup.sh")"
TARGET_DATABASE_URL="${SCRATCH_DATABASE_URL}" "${HERE}/restore.sh" "${DUMP}"
Q="SELECT (SELECT count(*) FROM users)||'|'||(SELECT count(*) FROM orders)||'|'||(SELECT count(*) FROM payments)||'|'||
          (SELECT coalesce(sum(amount_kobo),0) FROM payments WHERE allocated)||'|'||(SELECT count(*) FROM receipts)||'|'||
          (SELECT count(*) FROM audit_events)||'|'||(SELECT last_value FROM receipt_number_seq)"
A="$(psql -Atq "${SOURCE_DATABASE_URL}" -c "$Q")"; B="$(psql -Atq "${SCRATCH_DATABASE_URL}" -c "$Q")"
echo "source:   $A"; echo "restored: $B"
[ "$A" = "$B" ] || { echo "RESTORE VERIFICATION FAILED"; exit 1; }
T="$(psql -Atq "${SCRATCH_DATABASE_URL}" -c "SELECT count(*) FROM pg_trigger WHERE tgname IN ('audit_events_immutable','receipts_immutable')")"
[ "$T" = "2" ] || { echo "immutability triggers missing after restore"; exit 1; }
rm -rf "${BACKUP_DIR}"
echo "RESTORE VERIFIED"
