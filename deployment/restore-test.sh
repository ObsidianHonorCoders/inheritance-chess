#!/bin/sh
set -eu

repo_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
backup_directory="${1:?Usage: restore-test.sh BACKUP_DIRECTORY GAME_ID}"
game_id="${2:?Usage: restore-test.sh BACKUP_DIRECTORY GAME_ID}"
origin="${ICHESS_TEST_ORIGIN:-}"
username="${ICHESS_TEST_USERNAME:-}"
password="${ICHESS_TEST_PASSWORD:-}"
port="${ICHESS_RESTORE_TEST_PORT:-18081}"
python_bin="${PYTHON:-python3}"

if [ -z "$origin" ] || [ -z "$username" ] || [ -z "$password" ]; then
    printf 'Set ICHESS_TEST_ORIGIN, ICHESS_TEST_USERNAME, and ICHESS_TEST_PASSWORD.\n' >&2
    exit 1
fi
"$python_bin" "$repo_root/deployment/verify-backup.py" "$backup_directory"
public_host="$("$python_bin" -c 'import sys, urllib.parse; u=urllib.parse.urlsplit(sys.argv[1]); valid = u.scheme == "https" and u.hostname and not u.username and not u.password and not u.path and not u.query and not u.fragment; print(u.netloc) if valid else sys.exit(1)' "$origin")"
case "$port" in
    ''|*[!0-9]*) printf 'Restore test port must be numeric.\n' >&2; exit 1 ;;
esac
if [ "$port" -lt 1024 ] || [ "$port" -gt 65535 ]; then
    printf 'Restore test port must be between 1024 and 65535.\n' >&2
    exit 1
fi

project="ichess-restore-$(date +%s)-$$"
volume="${project}_ichess-data"
env_file="$(mktemp)"
copy_container="${project}-restore-copy"
umask 077
printf 'PUBLIC_HOSTNAME=%s\nICHESS_ALLOW_REGISTRATION=false\nLOCAL_SMOKE_PORT=%s\nCF_TUNNEL_TOKEN=\n' \
    "$public_host" "$port" > "$env_file"

compose() {
    docker compose --project-name "$project" --env-file "$env_file" \
        --file "$repo_root/deployment/compose.yaml" "$@"
}

cleanup() {
    result=$?
    trap - EXIT
    compose down --volumes --remove-orphans >/dev/null 2>&1 || true
    docker rm --force "$copy_container" >/dev/null 2>&1 || true
    docker volume rm "$volume" >/dev/null 2>&1 || true
    rm -f "$env_file"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker volume create \
    --label "com.docker.compose.project=$project" \
    --label "com.docker.compose.volume=ichess-data" "$volume" >/dev/null
docker create --name "$copy_container" --network none \
    --volume "$volume:/restore" alpine:3.22 sleep 120 >/dev/null
docker start "$copy_container" >/dev/null
for database in games.sqlite accounts.sqlite revocations.sqlite; do
    docker cp "$backup_directory/$database" "$copy_container:/restore/$database"
    for suffix in -wal -shm; do
        if [ -f "$backup_directory/$database$suffix" ]; then
            docker cp "$backup_directory/$database$suffix" "$copy_container:/restore/$database$suffix"
        fi
    done
done
docker exec "$copy_container" sh -ec '
    chown 10001:10001 /restore
    chmod 700 /restore
    chown 10001:10001 /restore/*.sqlite*
    chmod 600 /restore/*.sqlite*
'
docker rm --force "$copy_container" >/dev/null

compose up --build --detach
api_container="$(compose ps -q api)"
if [ -z "$api_container" ]; then
    printf 'Restore-test API container was not created.\n' >&2
    exit 1
fi

healthy=0
attempt=0
while [ "$attempt" -lt 60 ]; do
    status="$(docker inspect --format '{{.State.Health.Status}}' "$api_container" 2>/dev/null || true)"
    if [ "$status" = "healthy" ]; then
        healthy=1
        break
    fi
    state="$(docker inspect --format '{{.State.Status}}' "$api_container" 2>/dev/null || true)"
    if [ "$status" = "unhealthy" ] || [ "$state" = "exited" ] || [ "$state" = "dead" ]; then
        break
    fi
    attempt=$((attempt + 1))
    sleep 2
done
if [ "$healthy" -ne 1 ]; then
    compose logs --tail 50 api >&2 || true
    printf 'Restored API did not become healthy.\n' >&2
    exit 1
fi

ICHESS_TEST_BASE_URL="http://127.0.0.1:$port" \
ICHESS_TEST_ORIGIN="$origin" \
ICHESS_TEST_USERNAME="$username" \
ICHESS_TEST_PASSWORD="$password" \
ICHESS_TEST_GAME_ID="$game_id" \
    "$python_bin" "$repo_root/deployment/e2e-test.py"
printf 'Restore drill passed; the isolated test stack and its volume will now be removed.\n'
