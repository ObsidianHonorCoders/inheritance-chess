#!/bin/sh
set -eu

base_url="${SMOKE_BASE_URL:-http://127.0.0.1:18080}"
headers="$(mktemp)"
body="$(mktemp)"
trap 'rm -f "$headers" "$body"' EXIT HUP INT TERM

expect_status() {
    expected="$1"
    url="$2"
    shift 2
    actual="$(curl --silent --show-error --output "$body" --dump-header "$headers" \
        --write-out '%{http_code}' "$@" "$base_url$url")"
    if [ "$actual" != "$expected" ]; then
        printf 'Expected HTTP %s from %s, got %s\n' "$expected" "$url" "$actual" >&2
        cat "$body" >&2
        exit 1
    fi
}

expect_status 200 /
grep -qi '^Content-Security-Policy:' "$headers"
grep -qi '^Referrer-Policy: no-referrer' "$headers"
grep -qi '^X-Content-Type-Options: nosniff' "$headers"
grep -qi '^X-Frame-Options: DENY' "$headers"
grep -qi '^Permissions-Policy:' "$headers"
grep -qi '^Strict-Transport-Security:' "$headers"

for header in Content-Security-Policy Referrer-Policy X-Content-Type-Options X-Frame-Options Permissions-Policy Strict-Transport-Security; do
    count="$(grep -ic "^$header:" "$headers")"
    if [ "$count" -ne 1 ]; then
        printf 'Expected exactly one %s header, got %s\n' "$header" "$count" >&2
        exit 1
    fi
done

expect_status 200 /settings
grep -q '<div id="root"></div>' "$body"

expect_status 404 /api/v1/health/ready
expect_status 404 /api/v1/health/live

expect_status 401 /api/v1/session
grep -qi '^Cache-Control:.*no-store' "$headers"

printf 'Deployment smoke checks passed against %s\n' "$base_url"
