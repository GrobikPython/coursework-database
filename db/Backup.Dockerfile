FROM postgres:16-alpine
RUN apk add --no-cache openssh-client
COPY db/backup-worker.sh /backup-worker.sh
ENTRYPOINT ["sh", "/backup-worker.sh"]
