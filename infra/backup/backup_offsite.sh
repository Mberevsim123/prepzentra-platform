#!/usr/bin/env bash
# Nightly off-site copy (the "1" in 3-2-1): encrypted logical dump → S3-compatible object storage at a DIFFERENT
# provider from the database host (Cloudflare R2, Backblaze B2, AWS S3, GCS via HMAC, MinIO …).
# Runs as a Railway cron service inside the private network (no public database exposure); portable to an Azure
# Container Apps job or a Cloud Run job unchanged.
#
# Required: DATABASE_URL, BACKUP_S3_BUCKET, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, BACKUP_GPG_PUBLIC_KEY (ASCII-armoured
#           PUBLIC key only: this job can encrypt but never decrypt; the private key stays offline / in the verify job)
# Optional: BACKUP_S3_ENDPOINT (non-AWS providers), AWS_DEFAULT_REGION (default auto), BACKUP_ENVIRONMENT (default
#           production), BACKUP_KEEP_DAILY_DAYS=14, BACKUP_KEEP_WEEKLY_DAYS=60, BACKUP_KEEP_MONTHLY_DAYS=400,
#           BACKUP_PRUNE=1 (0: leave expiry to bucket lifecycle rules),
#           BACKUP_HEARTBEAT_URL (pinged on success, e.g. healthchecks.io, so a silent failure raises an alert)
set -euo pipefail
: "${DATABASE_URL:?}" "${BACKUP_S3_BUCKET:?}" "${AWS_ACCESS_KEY_ID:?}" "${AWS_SECRET_ACCESS_KEY:?}" "${BACKUP_GPG_PUBLIC_KEY:?}"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-auto}"
export PGSSLMODE="${PGSSLMODE:-require}"  # never read the database over an unencrypted connection
ENVIRONMENT="${BACKUP_ENVIRONMENT:-production}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ENDPOINT=(); [ -n "${BACKUP_S3_ENDPOINT:-}" ] && ENDPOINT=(--endpoint-url "${BACKUP_S3_ENDPOINT}")
s3() { aws "${ENDPOINT[@]}" s3 "$@"; }

WORK="$(mktemp -d)"; trap 'rm -rf "${WORK}"' EXIT
export GNUPGHOME="${WORK}/gnupg"; mkdir -m 700 "${GNUPGHOME}"
printf '%s\n' "${BACKUP_GPG_PUBLIC_KEY}" | gpg --batch --quiet --import
FPR="$(gpg --batch --with-colons --list-keys | awk -F: '/^fpr:/ {print $10; exit}')"
gpg --batch --quiet --import-ownertrust <<<"${FPR}:6:"

# libpq form for pg_dump (the app's SQLAlchemy URL may name the psycopg driver)
export DATABASE_URL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
OUT="$(BACKUP_DIR="${WORK}" BACKUP_GPG_RECIPIENT="${FPR}" "${HERE}/backup.sh")"
NAME="$(basename "${OUT}")"

# Grandfather-father-son tiers: the 1st of the month → monthly, Sundays → weekly, otherwise daily.
if [ "$(date -u +%d)" = "01" ]; then TIER=monthly; elif [ "$(date -u +%u)" = "7" ]; then TIER=weekly; else TIER=daily; fi
PREFIX="s3://${BACKUP_S3_BUCKET}/prepzendra/${ENVIRONMENT}"
s3 cp --only-show-errors "${OUT}" "${PREFIX}/${TIER}/${NAME}"
s3 cp --only-show-errors "${OUT}.sha256" "${PREFIX}/${TIER}/${NAME}.sha256"
printf '%s/%s\n' "${TIER}" "${NAME}" > "${WORK}/LATEST"
s3 cp --only-show-errors "${WORK}/LATEST" "${PREFIX}/LATEST"
echo "uploaded ${PREFIX}/${TIER}/${NAME} ($(du -h "${OUT}" | cut -f1))"

# Retention (also configure bucket lifecycle rules / object lock as a second line of defence).
prune() {
  local tier="$1" days="$2" cutoff
  cutoff="$(date -u -d "@$(( $(date +%s) - days * 86400 ))" +%Y%m%d)"
  s3 ls "${PREFIX}/${tier}/" | awk '{print $4}' | grep -E '^prepzendra-[0-9]{8}T' | while read -r key; do
    stamp="${key#prepzendra-}"; stamp="${stamp%%T*}"
    if [ "${stamp}" -lt "${cutoff}" ]; then s3 rm --only-show-errors "${PREFIX}/${tier}/${key}"; echo "pruned ${tier}/${key}"; fi
  done
}
# Recommended: BACKUP_PRUNE=0 with a write-only key, and let the bucket's lifecycle rules expire old copies, so a
# stolen backup key cannot delete backups. BACKUP_PRUNE=1 (default) prunes here and needs delete permission.
if [ "${BACKUP_PRUNE:-1}" = "1" ]; then
  prune daily "${BACKUP_KEEP_DAILY_DAYS:-14}"
  prune weekly "${BACKUP_KEEP_WEEKLY_DAYS:-60}"
  prune monthly "${BACKUP_KEEP_MONTHLY_DAYS:-400}"
fi

if [ -n "${BACKUP_HEARTBEAT_URL:-}" ]; then curl -fsS -m 10 --retry 3 "${BACKUP_HEARTBEAT_URL}" >/dev/null; fi
echo "off-site backup complete"
