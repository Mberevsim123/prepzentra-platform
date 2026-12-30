#!/usr/bin/env bash
# Restore a backup into TARGET_DATABASE_URL (never point this at production without an incident ticket).
# Usage: TARGET_DATABASE_URL=postgresql://... infra/backup/restore.sh backups/prepzendra-<stamp>.dump[.gpg]
set -euo pipefail
FILE="${1:?backup file}"; : "${TARGET_DATABASE_URL:?}"
(cd "$(dirname "${FILE}")" && sha256sum -c "$(basename "${FILE}").sha256")
if [[ "${FILE}" == *.gpg ]]; then
  # The decrypted copy holds every customer record: readable only by this user, and removed whatever happens next.
  umask 077; PLAIN="$(mktemp)"; trap 'rm -f "${PLAIN}"' EXIT
  gpg --batch --yes --decrypt "${FILE}" > "${PLAIN}"; FILE="${PLAIN}"
fi
pg_restore --clean --if-exists --no-owner --no-privileges --exit-on-error --dbname="${TARGET_DATABASE_URL}" "${FILE}"
echo "restored ${FILE}"
