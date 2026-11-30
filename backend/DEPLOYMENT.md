# Private Preview Deployment

## Supported Boundary

`ichess_service` is a native C++ origin for restricted untimed or simple initial-time-only chess behind an HTTPS reverse proxy and Cloudflare Tunnel. It is not a Cloudflare Worker. Do not publish the origin port. Local username/password registration, login, password change, and account deletion are supported; provider identities and out-of-band account recovery are not. The production frontend provides sign-in and registration UI, with registration disabled by default in the Compose configuration. Cloudflare Access may provide an additional gate, but the application does not currently verify Access JWTs or use forwarded identity headers.

The repository includes a single-host Docker Compose deployment in [`deployment/`](../deployment/). It keeps the API loopback-only by sharing its network namespace with the Nginx gateway and Tunnel connector, and persists the three SQLite stores in a named volume. Local container builds and proxy smoke tests do not replace verification on the target Linux host or against the real Cloudflare Tunnel.

## Container deployment

The supported layout is:

```text
Cloudflare HTTPS
  -> remotely-managed cloudflared tunnel
  -> Nginx gateway (127.0.0.1:8080 inside its shared container network namespace)
       /          -> frontend static assets
       /api/*     -> ichess_service (127.0.0.1:8081)
  -> local persistent Docker volume for the three SQLite files
```

The API and connector have no published ports. The only host port is the gateway smoke-check port, bound to `127.0.0.1`; it is not publicly reachable. Nginx hides both health routes, disables API proxy caching, preserves browser session/CSRF/version/idempotency headers, strips identity and forwarded-IP headers, and sets frontend security headers. Account registration is disabled by default.

On the Linux host:

1. Create a remotely-managed Cloudflare Tunnel and configure its public hostname to route to `http://localhost:8080`. The connector shares the gateway network namespace, so this is not a host port. Use a Cloudflare Access policy as an additional preview gate if appropriate; the backend does not validate Access JWTs.
2. Copy `deployment/.env.example` to `deployment/.env`. Set `PUBLIC_HOSTNAME` to the exact public hostname. Put the Tunnel token in `CF_TUNNEL_TOKEN` without committing or sharing the file. Keep `ICHESS_ALLOW_REGISTRATION=false` unless open registration is an intentional policy decision. For first-time staging account creation, restrict the hostname with Cloudflare Access first, briefly enable registration, create dedicated test accounts, then set it back to `false` and recreate the API service.
3. Build and start the services:

   ```sh
   docker compose --env-file deployment/.env -f deployment/compose.yaml --profile tunnel up -d --build
   ```

4. Confirm service health and the actual backing filesystem:

   ```sh
   docker compose --env-file deployment/.env -f deployment/compose.yaml ps
   docker compose --env-file deployment/.env -f deployment/compose.yaml exec api stat -f -c %T /var/lib/ichess
   ```

   Linux storage must be ext-family, XFS, Btrfs, or ZFS. The service intentionally rejects overlay, tmpfs, and network filesystems. Confirm the named volume is on durable host storage before using real accounts or games.
5. Run the proxy smoke checks from a host with `curl` and a POSIX shell:

   ```sh
   sh deployment/smoke-test.sh
   ```

   They verify frontend/SPA responses, unique security headers, private health routes, and an unauthenticated API response with `no-store`. Set `SMOKE_BASE_URL=https://your-hostname` when running the same checks from outside the host.
6. Exercise the authenticated path against a staging deployment. Use a dedicated test account; this creates one persistent test game and prints its ID:

   ```sh
   export ICHESS_TEST_BASE_URL=https://your-hostname
   export ICHESS_TEST_ORIGIN=https://your-hostname
   read -r ICHESS_TEST_USERNAME
   export ICHESS_TEST_USERNAME
   read -r -s ICHESS_TEST_PASSWORD
   printf '\n'
   export ICHESS_TEST_PASSWORD
   python3 deployment/e2e-test.py
   ```

   The test logs in, checks secure cookie attributes and private/no-store responses, creates or reads a game, logs out, logs in again, and verifies the game remains available. It does not print credentials. Do not run it against a production account or database.
7. Test a coordinated backup and isolated restore using the staging game ID from the previous test:

   ```sh
   export COMPOSE_PROJECT_NAME=inheritance-chess
   export ICHESS_COMPOSE_ENV_FILE=deployment/.env
   sh deployment/backup.sh /secure/backups/ichess-test-snapshot
   python3 deployment/verify-backup.py /secure/backups/ichess-test-snapshot
   export ICHESS_TEST_GAME_ID=PASTE_THE_TEST_GAME_ID_HERE
   sh deployment/restore-test.sh /secure/backups/ichess-test-snapshot "$ICHESS_TEST_GAME_ID"
   ```

   `backup.sh` briefly stops the API to make a cross-database-consistent snapshot, then restarts it. It refuses to overwrite a destination and creates owner-only database files. The restore drill starts a separate Compose project on `127.0.0.1:18081`, checks login and the saved game against restored data, then removes only that isolated project and its volume. The backup contains sensitive account hashes and revocation data; encrypt it and store it separately before retaining or transferring it. Do not use a production backup for this drill.
8. From a network outside the host, verify the public HTTPS hostname works, direct-origin access fails, health routes return 404, and API responses are not edge-cached. The authenticated test above should also be run through the real hostname before inviting users.

For local-only validation, omit `--profile tunnel`; the gateway remains available only on `127.0.0.1:18080` by default. Never use `ichess_backend_server` for this deployment. Back up the game, account, and revocation databases together using the procedures below; do not remove the named volume to upgrade or redeploy.

## Startup

Build `ichess_service` with the repository CMake preset. On Windows Debug its executable is `build/dev/backend/Debug/ichess_service.exe`. Supply these environment variables through the service manager:

| Variable | Requirement |
|---|---|
| `ICHESS_PUBLIC_ORIGIN` | Exact public HTTPS origin, for example `https://chess.example.com`, with no path or trailing slash. |
| `ICHESS_SESSION_FILE` | Optional absolute path to an owner-restricted JSON credential file for operator-provisioned preview sessions. Omit for local accounts only. |
| `ICHESS_DB_PATH` | Absolute path to a SQLite file on local durable storage; parent directory must exist. |
| `ICHESS_REVOCATION_DB_PATH` | Required absolute path to a dedicated revocation SQLite file in the same protected directory as the game database. |
| `ICHESS_ACCOUNT_DB_PATH` | Required absolute path to a dedicated SQLite account database in that same protected directory. |
| `ICHESS_ALLOW_REGISTRATION` | Optional `true` or `false`; defaults to `true` for the native service. Compose explicitly defaults it to `false`. Set `false` to close account creation while retaining login. |
| `ICHESS_MIN_FREE_STORAGE_BYTES` | Optional unsigned free-space reserve for the SQLite volume; defaults to 67108864 (64 MiB). Startup fails and readiness returns `503` below this reserve. |
| `ICHESS_PORT` | Optional integer 1-65535; defaults to 8080. Binding is always `127.0.0.1`. |

Missing or invalid configuration exits nonzero with a generic error. It never falls back to anonymous authentication or a public listener. Linux currently accepts ext-family, XFS, Btrfs, and ZFS backing filesystems; overlay/tmpfs/network storage is rejected by the runtime path policy. Verify your actual persistent mount before deployment.

Docker Compose is the supported deployment path provided by this repository. No systemd unit is included.

## Preview Credentials

The optional preview session file is a nonempty JSON array. Every entry has exactly `principal`, `token`, and `expires`: a bounded ASCII principal identifier, a cryptographically generated 64-character hexadecimal bearer token, and an integer Unix expiry in seconds, after startup time and at most 24 hours away. Generate each token with a trusted OS cryptographic tool; do not use repeated characters or example credentials. The file is limited to 64 KiB and 1024 entries. Local users can register at `POST /api/v1/auth/register` or log in at `POST /api/v1/auth/login`; both require the exact configured `Origin`. Usernames are 3-32 ASCII letters/digits/period/underscore/hyphen, case-insensitive, and passwords must be 12-1024 bytes. Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes, never plaintext; hash format version 1 uses 600,000 iterations, and the account DB migrates existing v1 hashes into that version marker. No plaintext password is persisted. Both endpoints set the secure session cookie and return a CSRF token. `POST /api/v1/auth/password` requires the current session, CSRF token, and current password; success changes the password, revokes all current sessions for that account, and issues a new cookie. There is no forgot-password/reset route because no verified recovery channel is configured. Login, registration and password change are protected by per-peer and global hash-work limits. `POST /api/v1/auth/logout` requires that session's CSRF token and revokes it.

Keep this file out of Git, logs, images, frontend bundles, and shared folders. On Unix it must be a regular file owned by the service user with no group/other access (mode 0600). On Windows ownership must match the service account and its ACL may grant access only to that account, SYSTEM, and Administrators. Symlink/reparse credential files are rejected. Protect the parent directories as well; file checks do not protect against a privileged administrator.

Provision each imported token to its intended preview browser only through a trusted, same-origin HTTPS mechanism that sets `__Host-ichess_session` with `Secure; HttpOnly; Path=/; SameSite=Strict`, no `Domain`, and expiry no later than the server session. Do not create a public endpoint that simply accepts a principal or returns these credentials. The Compose frontend provides account sign-in and optional registration; password recovery still requires operator support. The in-process trusted session API also returns a secure `Set-Cookie` value for future provider integration.

The browser obtains its session-bound CSRF token from `GET /api/v1/session`; writes require that token and the exact Origin. The production frontend supports sign-in, optional registration, and sign-out. Account creation is disabled by default in Compose; enable `ICHESS_ALLOW_REGISTRATION=true` only when an intentional signup window is required, then disable it again to close registration while retaining login. Password changes use `POST /api/v1/auth/password` with `currentPassword` and `newPassword`, and revoke the account's existing sessions before issuing a replacement. There is no out-of-band reset route without a verified delivery channel. CSRF tokens regenerate when the service imports sessions after restart. Session credentials are held in memory, while revoked token digests are persisted in the dedicated revocation database. Removing an entry from the file has no live effect: remove the credential and restart to stop importing it. In-process integrations can call `revoke_session`; persisted revocation prevents a still-valid imported credential from becoming active again after restart.

## Proxy and Tunnel

Use the topology `Cloudflare -> cloudflared -> private reverse proxy -> 127.0.0.1:8080`. Run the connector/proxy on the same host/network namespace as the loopback origin or use an explicit private transport; never change the bind to `0.0.0.0` to work around routing. Avoid other untrusted local applications on this host.

At the public reverse proxy:

- Block `/api/v1/health/` from external routing. Run health checks directly on loopback/private management access.
- Route `/api/` to the origin and serve frontend assets on the same HTTPS origin. Forward `Cookie`, `Origin`, CSRF, ETag, and idempotency headers unchanged. Reject malformed framing, limit bodies to 16 KiB, and bound connection/header/body timeouts.
- Disable caching for all `/api/` responses at both proxy and Cloudflare. Do not enable wildcard credentialed CORS.
- Strip client-supplied identity headers. The backend ignores forwarded IP headers and never derives identity from them.
- Apply tighter edge budgets to creation and expensive operations. Backend defaults are 120 requests/principal/minute and 240 requests/socket peer/minute. Behind a single proxy the peer allowance is shared across users, including probes. Tune and test through code/config review before expanding traffic; do not trust arbitrary forwarded addresses to split this budget.
- Add an explicit final unmatched Tunnel ingress rule returning 404 and firewall all direct-origin ingress. Use Access restrictions for the preview audience in addition to application sessions.

The backend has four workers and 64 queued connections. Queue overflow closes connections rather than promising a JSON response. Readiness covers game, revocation, and account storage, including SQLite journal/sync/security settings, and checks the configured free-space reserve on the shared SQLite volume. This is a threshold probe, not a guarantee that a future write will succeed. Simple game clocks start when Black joins; a background worker persists timeouts even without client traffic. Clock time uses wall-clock timestamps to survive restarts, so production hosts must keep system time synchronized. The two-second execution budget is cooperative at application checkpoints; it does not interrupt blocking OS calls, and SQLite lock waits are capped at one second. History replay is bounded at 4096 plies but still needs representative load tests.

## Operations and Release Checks

Run as a dedicated least-privilege account. Protect the database directory, including SQLite WAL/SHM files and backups. Use a supervisor for automatic restart, secure environment injection, and resource limits. Stop via SIGINT/SIGTERM where supported; verify supervisor shutdown deadlines in staging.

Use each store's `backup_to(path)` online backup API or an equivalent consistent snapshot procedure for all three databases; do not copy only the main file while WAL writes are active. The helper requires a new destination and never overwrites an existing backup. Stop or quiesce writes while taking the three files so they represent a coherent recovery point. Test restore on a separate instance and verify accounts, participants, full move history/repetition, versions, outcomes, retries, clocks, and revocation behavior. A stale revocation backup can restore a previously revoked but unexpired credential, so rotate/remove affected credentials after recovery from an older snapshot. Encrypt backups and define retention. The service schedules bounded idempotency cleanup every 60 seconds; alert on `idempotency_maintenance_failed` and retain an offline cleanup procedure for extended outages.

The deployment scripts make local and staging checks repeatable, but they do not prove a specific host, Cloudflare account, ingress policy, or expected traffic profile. Before inviting preview users, complete the real-host Tunnel and outside-network origin/cache checks, run the authenticated e2e and isolated backup/restore drills above, and qualify resource use on the target Linux host. Out-of-band password recovery is intentionally unsupported until a verified recovery channel is selected; keep the audience restricted and use dedicated preview accounts. CI builds/tests on Linux, Windows, and macOS. Request budgets, cooperative execution checkpoints, redacted request correlation, and aggregate metrics still require representative load qualification. Social login is optional and can later authenticate through the session-issuer interface. Increment clocks remain unsupported.