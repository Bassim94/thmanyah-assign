#!/bin/sh
# Database backups.
#
#   backup.sh loop             Keep a recent backup at all times
#   backup.sh once             Back up now
#   backup.sh list             List the backups, oldest first
#   backup.sh check            Succeed if the newest backup is recent
#   backup.sh restore FILE     Replace the data with a backup (a name, or "latest")
set -eu
cd /backups
PGPASSWORD=$(cat /run/secrets/db_admin_password)
export PGPASSWORD
max_age=$((BACKUP_INTERVAL_HOURS * 60))

list() {
    find . -name '*.dump' | sed 's|^\./||' | sort
}

recent() {
    [ -n "$(find . -name '*.dump' -mmin "-$1")" ]
}

backup() {
    name="$(date -u +%Y%m%dT%H%M%SZ).dump"
    find . -name '*.part' -mmin +60 -delete
    # The file gets its final name only when it is complete.
    if ! pg_dump --format=custom --file="$name.part"; then
        rm -f "$name.part"
        return 1
    fi
    mv "$name.part" "$name"
    list | sort -r | tail -n "+$((BACKUP_KEEP + 1))" | xargs -r rm -f --
    echo "saved $name"
}

case "${1:-}" in
loop)
    while :; do
        recent "$max_age" || backup || echo "backup failed, trying again in 30 seconds" >&2
        sleep 30
    done
    ;;
once) backup ;;
list) list ;;
check) recent "$((max_age + 10))" ;;
restore)
    file=${2:?give a backup name, or latest}
    [ "$file" != latest ] || file=$(list | tail -n 1)
    [ -f "$file" ] || { echo "backup not found: $file" >&2; exit 1; }
    # One transaction: either the whole backup is restored or nothing changes.
    pg_restore --dbname="$PGDATABASE" --clean --if-exists --single-transaction --exit-on-error "$file"
    echo "restored $file"
    ;;
*)
    echo "usage: backup.sh loop|once|list|check|restore FILE" >&2
    exit 2
    ;;
esac
