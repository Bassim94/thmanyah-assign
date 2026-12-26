FROM postgres:18.7-alpine
COPY --chmod=0755 backup.sh /usr/local/bin/backup.sh
COPY --chmod=0755 init.sh /docker-entrypoint-initdb.d/10-media.sh
RUN install -d -o postgres -g postgres -m 0700 /backups
USER postgres
