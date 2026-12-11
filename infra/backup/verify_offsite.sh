#!/usr/bin/env bash
# Automated restore drill for the off-site copy: fetch the LATEST encrypted dump, check its checksum and age, decrypt,
# restore into a scratch database and assert integrity. A backup that has never been restored is not a backup.
#
# Required: SCRATCH_DATABASE_URL (an EMPTY throwaway database; never production), BACKUP_S3_BUCKET, AWS_ACCESS_KEY_ID,
#           AWS_SECRET_ACCESS_KEY, BACKUP_GPG_PRIVATE_KEY (ASCII-armoured)
# Optional: BACKUP_S3_ENDPOINT, AWS_DEFAULT_REGION, BACKUP_ENVIRONMENT (default production), BACKUP_MAX_AGE_HOURS=36,
#           BACKUP_ALLOW_EMPTY=1 (drills against a database with no users)
set -euo pipefail
: "${SCRATCH_DATABASE_URL:?}" "${BACKUP_S3_BUCKET:?}" "${AWS_ACCESS_KEY_ID:?}" "${AWS_SECRET_ACCESS_KEY:?}" "${BACKUP_GPG_PRIVATE_KEY:?}"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-auto}"
PREFIX="s3://${BACKUP_S3_BUCKET}/prepzendra/${BACKUP_ENVIRONMENT:-production}"
ENDPOINT=(); [ -n "${BACKUP_S3_ENDPOINT:-}" ] && ENDPOINT=(--endpoint-url "${BACKUP_S3_ENDPOINT}")
s3() { aws "${ENDPOINT[@]}" s3 "$@"; }
WORK="$(mktemp -d)"; trap 'rm -rf "${WORK}"' EXIT
export GNUPGHOME="${WORK}/gnupg"; mkdir -m 700 "${GNUPGHOME}"
printf '%s\n' "${BACKUP_GPG_PRIVATE_KEY}" | gpg --batch --quiet --import

s3 cp --only-show-errors "${PREFIX}/LATEST" "${WORK}/LATEST"
KEY="$(tr -d '[:space:]' < "${WORK}/LATEST")"; NAME="$(basename "${KEY}")"
s3 cp --only-show-errors "${PREFIX}/${KEY}" "${WORK}/${NAME}"
s3 cp --only-show-errors "${PREFIX}/${KEY}.sha256" "${WORK}/${NAME}.sha256"
(cd "${WORK}" && sha256sum -c "${NAME}.sha256")

# Freshness: the nightly job must actually be running.
STAMP="${NAME#prepzendra-}"; STAMP="${STAMP%%.*}"   # 20261211T010000Z
TAKEN="$(date -u -d "${STAMP:0:4}-${STAMP:4:2}-${STAMP:6:2}T${STAMP:9:2}:${STAMP:11:2}:${STAMP:13:2}Z" +%s)"
AGE_H=$(( ($(date +%s) - TAKEN) / 3600 ))
echo "latest backup ${KEY} is ${AGE_H}h old"
[ "${AGE_H}" -le "${BACKUP_MAX_AGE_HOURS:-36}" ] || { echo "BACKUP TOO OLD: the nightly off-site job is not running"; exit 1; }

if [ -n "${BACKUP_GPG_PASSPHRASE:-}" ]; then
  # The passphrase arrives on a file descriptor, never on the command line where other processes could read it.
  gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --decrypt "${WORK}/${NAME}" \
    > "${WORK}/restore.dump" 3<<<"${BACKUP_GPG_PASSPHRASE}"
else
  gpg --batch --quiet --decrypt "${WORK}/${NAME}" > "${WORK}/restore.dump"
fi
pg_restore --no-owner --no-privileges --exit-on-error --dbname="${SCRATCH_DATABASE_URL}" "${WORK}/restore.dump"

q() { psql -Atq "${SCRATCH_DATABASE_URL}" -c "$1"; }
echo "schema version: $(q 'SELECT version_num FROM alembic_version')"
echo "rows: users=$(q 'SELECT count(*) FROM users') orders=$(q 'SELECT count(*) FROM orders') payments=$(q 'SELECT count(*) FROM payments') receipts=$(q 'SELECT count(*) FROM receipts') audit=$(q 'SELECT count(*) FROM audit_events')"
[ "$(q "SELECT count(*) FROM pg_trigger WHERE tgname IN ('audit_events_immutable','receipts_immutable')")" = "2" ] \
  || { echo "immutability triggers missing after restore"; exit 1; }
if [ "${BACKUP_ALLOW_EMPTY:-0}" != "1" ]; then  # CI drills restore a freshly migrated, user-less database
  [ "$(q 'SELECT count(*) FROM users')" -gt 0 ] || { echo "restored database has no users: dump is empty"; exit 1; }
fi
echo "OFF-SITE BACKUP VERIFIED"
