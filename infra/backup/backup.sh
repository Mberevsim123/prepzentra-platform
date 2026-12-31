#!/usr/bin/env bash
# Encrypted logical backup of PostgreSQL (plan §18.1). Complements managed PITR, does not replace it.
# Requires: DATABASE_URL (libpq form), BACKUP_DIR, BACKUP_GPG_RECIPIENT (optional; strongly recommended).
set -euo pipefail
: "${DATABASE_URL:?}"; BACKUP_DIR="${BACKUP_DIR:-./backups}"
umask 077
mkdir -p "${BACKUP_DIR}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${BACKUP_DIR}/prepzendra-${STAMP}.dump"
pg_dump --format=custom --no-owner --no-privileges --file="${OUT}" "${DATABASE_URL}"
# checksums name the file only (not the path), so they verify wherever the pair is copied
checksum() { (cd "$(dirname "$1")" && sha256sum "$(basename "$1")" > "$(basename "$1").sha256"); }
checksum "${OUT}"
if [ -n "${BACKUP_GPG_RECIPIENT:-}" ]; then
  gpg --batch --yes --cipher-algo AES256 --recipient "${BACKUP_GPG_RECIPIENT}" --encrypt "${OUT}" && rm -f "${OUT}" "${OUT}.sha256"
  OUT="${OUT}.gpg"; checksum "${OUT}"
fi
echo "${OUT}"
