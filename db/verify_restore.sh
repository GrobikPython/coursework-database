#!/bin/sh
set -eu

work=$(mktemp -d)
container=
cleanup() {
    if [ -n "$container" ]; then docker stop "$container" >/dev/null; fi
}
trap cleanup EXIT

docker compose exec -T db pg_dump -U uk_user -d uk_manager --format=custom > "$work/backup.dump"
container=$(docker run --rm -d -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16-alpine)
attempt=0
until docker exec "$container" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    [ "$attempt" -lt 30 ]
    sleep 1
done
docker exec "$container" createdb -U postgres restored
docker exec -i "$container" pg_restore -U postgres -d restored --exit-on-error --no-owner --no-acl < "$work/backup.dump"

query="SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
source_sql() { docker compose exec -T db psql -XAt -v ON_ERROR_STOP=1 -U uk_user -d uk_manager -c "$1" </dev/null; }
target_sql() { docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U postgres -d restored -c "$1"; }
source_sql "$query" > "$work/source.tables"
target_sql "$query" > "$work/restored.tables"
diff -u "$work/source.tables" "$work/restored.tables"
while IFS= read -r table; do
    case "$table" in *[!a-z_]*|'') exit 1 ;; esac
    query="SELECT count(*), md5(coalesce(string_agg(to_jsonb(t)::text, E'\\n' ORDER BY to_jsonb(t)::text), '')) FROM public.$table t"
    original=$(source_sql "$query")
    restored=$(target_sql "$query")
    [ "$original" = "$restored" ] || { printf 'Различаются данные %s\n' "$table" >&2; exit 1; }
    printf '%s: %s строк, данные совпадают\n' "$table" "${restored%%|*}"
done < "$work/source.tables"
query="SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid), convalidated FROM pg_constraint WHERE connamespace='public'::regnamespace ORDER BY 1,2"
source_sql "$query" > "$work/source.constraints"
target_sql "$query" > "$work/restored.constraints"
diff -u "$work/source.constraints" "$work/restored.constraints"
printf 'Восстановление проверено. Архив и протокол сравнения: %s\n' "$work"
