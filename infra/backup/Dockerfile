# Off-site backup job image (Railway cron service / Azure Container Apps job / Cloud Run job).
# pg_dump must be at least the server's major version; newer clients dump older servers, so track the newest major
# the platform runs: change the tag and its fingerprint together.
FROM postgres:18-alpine@sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5
# gosu (bundled for the postgres entrypoint, unused here) is a Go binary that trips the image scan: remove it.
RUN apk upgrade --no-cache && apk add --no-cache bash aws-cli gnupg curl coreutils \
    && rm -f /usr/local/bin/gosu /usr/local/bin/su-exec \
    && addgroup -S backup && adduser -S -G backup -h /home/backup backup
WORKDIR /opt/backup
COPY --chmod=0555 backup.sh backup_offsite.sh verify_offsite.sh restore.sh ./
USER backup
ENTRYPOINT []
CMD ["/opt/backup/backup_offsite.sh"]
