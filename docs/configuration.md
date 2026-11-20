# Server configuration

The server reads its settings from environment variables when it starts. They describe the instance only: per-user preferences live in the database. Login providers (Google, OIDC) aren't environment settings either: an admin enters them on the server's setup page (decision 0015).

To run your own server, follow [deploy/compose/README.md](../deploy/compose/README.md): its Compose stack fills in most of these from a short `.env`.

An empty value counts as unset, so `SENTRY_DSN=` in an `.env` file switches error tracking off. Invalid settings stop the server at start with a message naming each one.

| Variable | Default | What it does |
| --- | --- | --- |
| `DATABASE_URL` | required | Postgres connection URL, `postgresql://user:password@host:5432/dbname`. `postgres://` works too, and so does a Unix socket: `postgresql:///dbname?host=/var/run/postgresql`. The server always connects with psycopg 3, so naming another driver is an error. |
| `SECRET_KEY` | required, except by `migrate` | At least 32 random characters, for example from `openssl rand -base64 32`. The server derives every key from it: the one that signs access tokens, the one that encrypts stored client secrets, and the ones for the login cookie and rate limits (decision 0020). Keep it secret and keep it stable; see "Changing the secret key" below. |
| `BASE_URL` | `http://localhost:8000` | The address people and apps reach this server at, such as `https://teimerr.example`: scheme and host, no path. Login redirects, the setup page and tokens name it, so it must match what the browser shows. Plain `http://` works only for `localhost`. |
| `SIGNUP_MODE` | `invite` | `invite`: after the first admin, a new person needs an invite link from an admin. `open`: anyone who can sign in with the login provider gets an account. |
| `WEB_APP_DIR` | unset | The web app's build, the `dist` folder `pnpm --filter @teimerr/app web:export` writes. The server serves it at `/`, so the web app shares the server's origin, which its sign-in needs (its redirect URI is `BASE_URL/auth`). Unset: the server serves the API only. The container image sets it. |
| `TRUSTED_PROXIES` | `127.0.0.1` | The reverse proxies whose `X-Forwarded-For` and `X-Forwarded-Proto` the server believes, as comma-separated addresses or networks, or `*` for any. Rate limits count by the client address, so set it to your proxy. The Compose stack in `deploy/compose` sets it to its network's subnet, where Caddy is. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`, in any case. Health checks are logged at `DEBUG`. |
| `LOG_FORMAT` | `json` | `json` writes one JSON object per line to stderr. `console` is easier to read during development. |
| `SENTRY_DSN` | unset | Sends the server's unhandled exceptions to Sentry, or to a service that accepts Sentry's SDK, such as GlitchTip. See "Error reports" below. |
| `SENTRY_ENVIRONMENT` | `production` | The environment name on error reports from the server and from the app, for example `staging`. |
| `APP_SENTRY_DSN` | unset | Handed to the app through `GET /api/server-info`. While connected to this server, the app sends its crash reports there; unset, it sends none (decision 0016). Must be `https://`. |

## Running the server

```sh
docker compose up -d --wait db
export DATABASE_URL=postgresql://teimerr:teimerr@localhost:5432/teimerr
export SECRET_KEY=$(openssl rand -base64 32)   # keep the same one between runs
uv run teimerr migrate
LOG_FORMAT=console uv run teimerr web
LOG_FORMAT=console uv run teimerr worker   # in a second terminal
```

`teimerr migrate` brings the database schema up to date. Run it after every upgrade, before `web` and `worker` start; running it again changes nothing. `teimerr web` listens on `127.0.0.1:8000`. Inside a container, pass `--host 0.0.0.0`. If newer code migrated the database (a newer release, or a branch with a migration this one lacks), `migrate` stops with `database_revision_unknown` and exit code 4: going back isn't supported (decision 0034).

`teimerr worker` runs the background jobs: periodic work for each user, and hourly housekeeping. Run one or more next to `web`, with the same settings. It stops on `SIGTERM`, giving running jobs 8 seconds to finish; one that doesn't is aborted, and a job left behind by a worker that was killed is put back in the queue within a minute.

`teimerr --version` prints the server's version, the API versions it serves and the oldest app it works with.

The container image `ghcr.io/teimerr/teimerr` runs the same commands: `teimerr web --host 0.0.0.0` by default, `teimerr worker` and `teimerr migrate` when named. It sets `WEB_APP_DIR` to the web app built into it. Releases have tags like `1.2.0`; every commit on main is `sha-<7 characters>`, and the newest is `edge` ([docs/releases/README.md](releases/README.md)).

## Database

Teimerr needs Postgres 18 or newer with the pgvector extension, for example the `pgvector/pgvector:pg18` image.

- **A direct connection.** Point `DATABASE_URL` at Postgres itself, not at a connection pooler. Every connection starts with a role and search path set in its startup options, which a pooler may drop or share between clients. Live updates and the worker also hold `LISTEN` connections, which a pooler in transaction mode (PgBouncer's default) silently drops; check this on managed Postgres, where the default address is sometimes a pooler.
- **The login in `DATABASE_URL` owns the schema.** It should own the database. The first `teimerr migrate` installs `vector` and creates three roles without login, `teimerr_app`, `teimerr_system` and `teimerr_queue`, which the server switches to while it works (decisions 0017 and 0023). The job queue's tables live in a schema of their own, `procrastinate`. That needs a superuser, or a login with `CREATEROLE` on a server where pgvector is already installed, which is what managed Postgres providers usually give their admin user.
- **Roles belong to the whole Postgres server**, not to one database, so several Teimerr databases on one server share them. If another login created them, the migration stops and prints the `GRANT` for a superuser to run.

## First start and login providers

A new server has no login provider, so nobody can sign in yet. While it has no users, `teimerr web` writes a setup code and the address of the setup screen to its log at every start (event `setup_code`; codes last 24 hours). Open `BASE_URL/setup`, enter the code, and add a login provider. The setup screen is part of the web app, so the server needs `WEB_APP_DIR`.

1. In a Google Cloud project of your own, create an OAuth client of type **Web application**.
2. Add the redirect URI the setup page shows, `BASE_URL/oauth/callback/google`.
3. Set the OAuth consent screen to **In production**. Login asks only for `openid email profile`, which needs no verification by Google. (Phase 2 adds calendar scopes to the same client.)
4. Paste the client ID and secret into the setup screen and sign in with Google there. The provider is saved only once that sign-in works, and you become the server's admin, signed in to the web app.

After that, an admin changes the provider from the app's account screen, which opens the same screen with a code that works once, for 10 minutes. Signing in there with an account the server doesn't know saves the provider but signs nobody in. If the provider stops working (say the client was deleted), run `teimerr setup-code` on the server: it prints a code that opens the page without signing in, valid for an hour. Whoever finishes setup with it becomes an admin.

With `SIGNUP_MODE=invite`, admins create invite links in the app. Each link works once, for 7 days.

## Push notifications

The worker sends notifications to the iOS and Android apps through Expo's push service, which relays them to Apple and Google. There is nothing to set up: every Teimerr server uses Expo's public API, without credentials. The worker needs outbound HTTPS to `exp.host`.

Notifications carry at most a task title and an ID. A phone registers its push token when the app starts; signing the phone out removes it. When Expo can't be reached or answers that it is busy, the worker tries again after 4 seconds, then 16 seconds, 1 minute, 4 minutes and 17 minutes, and then gives up on that notification. When Expo may have taken a notification but its answer never arrived, the worker doesn't send it again, so no phone gets it twice; the job fails and is reported.

## Changing the secret key

Changing `SECRET_KEY` signs nobody out: apps refresh their access tokens on the next request. But the stored client secrets can no longer be read, so nobody can sign in until an admin enters the provider again: run `teimerr setup-code` and finish setup.

## Error reports

With `SENTRY_DSN` set, the server reports exceptions that no handler caught, tagged with the request ID that also appears in its logs and in the `X-Request-ID` response header. Reports leave out:

- request bodies, query strings, cookies, and every header except `Accept`, `Content-Type`, `Content-Length`, `User-Agent` and `X-Request-ID`;
- local variables in stack frames;
- breadcrumbs and log records;
- the messages of database and validation errors, which can quote rows and input.

The server's own error log leaves out those messages too, and keeps their type and stack trace. Errors the server answers on purpose, such as a 404 or a 503 while the database is down, aren't reported.

## Request IDs

Every response carries an `X-Request-ID` header with a new UUIDv7, which also appears in the problem body of an error, on every log line of the request, and on its error report. A client may send its own `X-Request-ID` (up to 128 letters, digits and `._:-`); the server logs it as `client_request_id` next to its own ID.
