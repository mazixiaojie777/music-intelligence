#!/bin/sh
set -eu
file=${1:?Usage: sh scripts/restore.sh backup.dump new_database}
target=${2:?A new target database is required}
case "$target" in
  [a-zA-Z_]*) ;;
  *) echo "Invalid database name" >&2; exit 2 ;;
esac
case "$target" in
  *[!a-zA-Z_0-9]*) echo "Invalid database name" >&2; exit 2 ;;
esac
[ "${#target}" -le 63 ] && [ -s "$file" ]
docker compose exec -T postgres sh -c 'pg_restore --list' < "$file" > /dev/null
docker compose exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" -O "$POSTGRES_APP_USER" -- "$1"' sh "$target"
docker compose exec -T postgres sh -c 'pg_restore --exit-on-error --single-transaction --no-owner --no-privileges --role="$POSTGRES_APP_USER" -U "$POSTGRES_USER" -d "$1"' sh "$target" < "$file"
printf 'Restored to database %s\n' "$target"
