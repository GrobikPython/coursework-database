#!/bin/sh
set -eu
umask 077
mkdir -p /backups

make_backup() {
    name="uk-$(date -u +%Y%m%dT%H%M%SZ).dump"
    if pg_dump -Fc -f "/backups/$name.partial" &&
       mv "/backups/$name.partial" "/backups/$name"; then
        find /backups -type f -name 'uk-*.dump' -mtime +6 -delete
        if [ -n "${BACKUP_REMOTE:-}" ]; then
            if ! sftp -o BatchMode=yes -o StrictHostKeyChecking=yes -b - "$BACKUP_REMOTE" <<EOF
put /backups/$name $name.partial
rename $name.partial $name
EOF
            then
                printf '%s ERROR SFTP %s\n' "$(date -u +%FT%TZ)" "$name" >> /backups/status.log
                return
            fi
        fi
        target=local
        if [ -n "${BACKUP_REMOTE:-}" ]; then target=sftp; fi
        printf '%s OK %s %s\n' "$(date -u +%FT%TZ)" "$target" "$name" >> /backups/status.log
    else
        printf '%s ERROR pg_dump %s\n' "$(date -u +%FT%TZ)" "$name" >> /backups/status.log
    fi
}

next=0
while :; do
    now=$(date +%s)
    if [ "$now" -ge "$next" ] || [ -f /backups/request ]; then
        if [ -f /backups/request ]; then unlink /backups/request; fi
        make_backup
        next=$((now + BACKUP_INTERVAL_SECONDS))
    fi
    sleep 5
done
