#!/usr/bin/env python3
"""Exercise the authenticated game flow through the configured deployment gateway."""

import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.cookies import SimpleCookie


def fail(message):
    raise RuntimeError(message)


def request(base_url, path, method="GET", headers=None, body=None):
    request_headers = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        base_url + path, data=data, headers=request_headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()
    except (OSError, urllib.error.URLError) as error:
        fail(f"{method} {path} could not reach the deployment ({type(error).__name__})")


def expect_status(result, expected, description):
    status, _, body = result
    if status != expected:
        detail = body.decode("utf-8", errors="replace")[:300]
        fail(f"{description}: expected HTTP {expected}, received {status}: {detail}")


def parse_json(result, description):
    try:
        return json.loads(result[2])
    except (ValueError, UnicodeDecodeError):
        fail(f"{description}: response was not valid JSON")


def authenticate(base_url, origin, username, password, route, expected_status, description):
    result = request(
        base_url,
        route,
        method="POST",
        headers={"Origin": origin},
        body={"username": username, "password": password},
    )
    expect_status(result, expected_status, description)
    response = parse_json(result, description)
    csrf_token = response.get("csrfToken")
    if not isinstance(csrf_token, str) or len(csrf_token) < 32:
        fail("login did not return a valid CSRF token")

    cookies = SimpleCookie()
    for header in result[1].get_all("Set-Cookie", []):
        cookies.load(header)
    cookie = cookies.get("__Host-ichess_session")
    if cookie is None or not cookie.value:
        fail("login did not set the session cookie")
    if (
        not cookie["secure"]
        or not cookie["httponly"]
        or cookie["path"] != "/"
        or cookie["samesite"].lower() != "strict"
        or cookie["domain"]
    ):
        fail("session cookie is missing required __Host- cookie attributes")
    return f"{cookie.key}={cookie.value}", csrf_token


def login(base_url, origin, username, password):
    return authenticate(
        base_url, origin, username, password, "/api/v1/auth/login", 200, "login"
    )


def register(base_url, origin, username, password):
    return authenticate(
        base_url, origin, username, password, "/api/v1/auth/register", 201, "registration"
    )


def validate_game_response(result, game_id):
    game = parse_json(result, "game read")
    if game.get("gameId") != game_id:
        fail("game response did not match the requested ID")
    etag = result[1].get("ETag", "")
    if etag.startswith("W/") or not (etag.startswith('"') and etag.endswith('"')):
        fail("game response did not return a strong ETag")
    if "no-store" not in result[1].get("Cache-Control", "").lower():
        fail("game response is cacheable")


def main():
    base_url = os.environ.get("ICHESS_TEST_BASE_URL", "http://127.0.0.1:18080").rstrip("/")
    origin = os.environ.get("ICHESS_TEST_ORIGIN", "")
    username = os.environ.get("ICHESS_TEST_USERNAME", "")
    password = os.environ.get("ICHESS_TEST_PASSWORD", "")
    game_id = os.environ.get("ICHESS_TEST_GAME_ID", "")
    register_account = os.environ.get("ICHESS_TEST_REGISTER", "false").lower()

    parsed_base = urllib.parse.urlsplit(base_url)
    parsed_origin = urllib.parse.urlsplit(origin)
    if parsed_base.scheme not in ("http", "https") or not parsed_base.netloc or parsed_base.path:
        fail("ICHESS_TEST_BASE_URL must be an HTTP(S) origin with no path")
    if (
        parsed_origin.scheme != "https"
        or not parsed_origin.netloc
        or parsed_origin.path
        or parsed_origin.query
        or parsed_origin.fragment
        or parsed_origin.username
        or parsed_origin.password
    ):
        fail("ICHESS_TEST_ORIGIN must be the configured public HTTPS origin")
    if register_account not in ("true", "false"):
        fail("ICHESS_TEST_REGISTER must be true or false")
    if register_account == "true":
        if bool(username) != bool(password):
            fail("Supply both staging credentials or neither when registering a test account")
        if not username:
            username = f"deploytest{secrets.token_hex(5)}"
            password = secrets.token_urlsafe(24)
    elif not username or not password:
        fail("Set staging account credentials or enable ICHESS_TEST_REGISTER in a disposable deployment")

    home = request(base_url, "/")
    expect_status(home, 200, "frontend")
    for header in ("Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy"):
        if not home[1].get(header):
            fail(f"frontend response is missing {header}")

    for route in ("/api/v1/health/live", "/api/v1/health/ready"):
        expect_status(request(base_url, route), 404, f"private health route {route}")

    session = request(base_url, "/api/v1/session")
    expect_status(session, 401, "unauthenticated session")
    if "no-store" not in session[1].get("Cache-Control", "").lower():
        fail("unauthenticated session response is cacheable")

    if register_account == "true":
        cookie, csrf_token = register(base_url, origin, username, password)
    else:
        cookie, csrf_token = login(base_url, origin, username, password)
    if game_id:
        result = request(
            base_url, f"/api/v1/games/{urllib.parse.quote(game_id, safe='')}",
            headers={"Cookie": cookie},
        )
        expect_status(result, 200, "restored game read")
        validate_game_response(result, game_id)
    else:
        result = request(
            base_url,
            "/api/v1/games",
            method="POST",
            headers={
                "Cookie": cookie,
                "Origin": origin,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": f"deploy-e2e-{uuid.uuid4().hex}",
            },
            body={},
        )
        expect_status(result, 201, "game creation")
        game_id = parse_json(result, "game creation").get("gameId")
        if not isinstance(game_id, str) or not game_id:
            fail("game creation did not return a game ID")
        etag = result[1].get("ETag", "")
        if etag.startswith("W/") or not (etag.startswith('"') and etag.endswith('"')):
            fail("game creation did not return a strong ETag")

    logout = request(
        base_url,
        "/api/v1/auth/logout",
        method="POST",
        headers={
            "Cookie": cookie,
            "Origin": origin,
            "X-CSRF-Token": csrf_token,
            "Idempotency-Key": f"deploy-e2e-{uuid.uuid4().hex}",
        },
        body={},
    )
    expect_status(logout, 200, "logout")
    expect_status(request(base_url, "/api/v1/session", headers={"Cookie": cookie}), 401, "revoked session")

    cookie, _ = login(base_url, origin, username, password)
    result = request(
        base_url,
        f"/api/v1/games/{urllib.parse.quote(game_id, safe='')}",
        headers={"Cookie": cookie},
    )
    expect_status(result, 200, "game read after re-login")
    validate_game_response(result, game_id)

    print("Authenticated deployment checks passed.")
    print(f"ICHESS_TEST_GAME_ID={game_id}")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(f"Deployment test failed: {error}", file=sys.stderr)
        sys.exit(1)
