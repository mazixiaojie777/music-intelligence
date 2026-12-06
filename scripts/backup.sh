#!/bin/sh
set -eu
umask 077
destination=${1:-backups/music-$(date -u +%Y%m%dT%H%M%SZ).dump}
if [ -e "$destination" ]; then
  echo "Backup destination already exists" >&2
  exit 1
fi
mkdir -p "$(dirname "$destination")"
temporary=$(mktemp "$(dirname "$destination")/.music-backup.XXXXXX")
trap 'rm -f "$temporary"' EXIT HUP INT TERM
docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$temporary"
ln "$temporary" "$destination"
printf '%s\n' "$destination"
