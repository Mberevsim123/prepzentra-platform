# Off-site backup job image (Railway cron service / Azure Container Apps job / Cloud Run job).
# pg_dump must be at least the server's major version; newer clients dump older servers, so track the newest major
# the platform runs (override with --build-arg PG_MAJOR=…).
ARG PG_MAJOR=18
FROM postgres:${PG_MAJOR}-alpine
RUN apk add --no-cache bash aws-cli gnupg curl coreutils \
    && addgroup -S backup && adduser -S -G backup -h /home/backup backup
WORKDIR /opt/backup
COPY --chmod=0555 backup.sh backup_offsite.sh verify_offsite.sh restore.sh ./
USER backup
ENTRYPOINT []
CMD ["/opt/backup/backup_offsite.sh"]
