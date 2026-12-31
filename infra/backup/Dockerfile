# Off-site backup job image (Railway cron service / Azure Container Apps job / Cloud Run job).
# pg_dump must be at least the server's major version; newer clients dump older servers, so track the newest major
# the platform runs: change the tag and its fingerprint together.
FROM postgres:19-alpine@sha256:6b82e2d3451fb17269ec8993e3aaad8e02f8d729c8c207a0a3cb83a3e938b6b8
# gosu (bundled for the postgres entrypoint, unused here) is a Go binary that trips the image scan: remove it.
RUN apk upgrade --no-cache && apk add --no-cache bash aws-cli gnupg curl coreutils \
    && rm -f /usr/local/bin/gosu /usr/local/bin/su-exec \
    && addgroup -S backup && adduser -S -G backup -h /home/backup backup
WORKDIR /opt/backup
COPY --chmod=0555 backup.sh backup_offsite.sh verify_offsite.sh restore.sh ./
USER backup
ENTRYPOINT []
CMD ["/opt/backup/backup_offsite.sh"]
