#!/bin/sh
set -eu

repo_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
compose_file="${ICHESS_COMPOSE_FILE:-$repo_root/deployment/compose.yaml}"
env_file="${ICHESS_COMPOSE_ENV_FILE:-$repo_root/deployment/.env}"
project="${COMPOSE_PROJECT_NAME:-inheritance-chess}"
destination="${1:?Usage: backup.sh NEW_BACKUP_DIRECTORY}"

if [ ! -f "$env_file" ]; then
    printf 'Compose environment file not found: %s\n' "$env_file" >&2
    exit 1
fi
if [ -e "$destination" ]; then
    printf 'Backup destination already exists; refusing to overwrite it.\n' >&2
    exit 1
fi

umask 077
mkdir -m 700 -- "$destination"

compose() {
    docker compose --project-name "$project" --env-file "$env_file" \
        --file "$compose_file" "$@"
}

api_container="$(compose ps -q api)"
if [ -z "$api_container" ] || [ "$(docker inspect --format '{{.State.Running}}' "$api_container")" != "true" ]; then
    printf 'The configured API container is not running.\n' >&2
    exit 1
fi

api_stopped=0
cleanup() {
    result=$?
    trap - EXIT
    if [ "$api_stopped" -eq 1 ]; then
        if ! compose start api >/dev/null; then
            printf 'Backup was taken, but the API did not restart; start it manually.\n' >&2
            result=1
        fi
    fi
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

api_stopped=1
compose stop --timeout 20 api >/dev/null
docker cp "$api_container:/var/lib/ichess/." "$destination/"

for database in games.sqlite accounts.sqlite revocations.sqlite; do
    if [ ! -s "$destination/$database" ]; then
        printf 'Backup is missing or empty: %s\n' "$database" >&2
        exit 1
    fi
done

find "$destination" -maxdepth 1 -type f -exec chmod 600 {} \;
(
    cd "$destination"
    for database in *.sqlite*; do
        [ -f "$database" ] || continue
        sha256sum "$database"
    done > manifest.sha256
)
chmod 600 "$destination/manifest.sha256"
printf 'Protected database snapshot created at %s\n' "$destination"
