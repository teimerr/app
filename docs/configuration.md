# Server configuration

The server reads its settings from environment variables when it starts. They describe the instance only: per-user preferences live in the database. Login providers (Google, OIDC) aren't environment settings either: an admin enters them on the server's setup page (decision 0015).

An empty value counts as unset, so `SENTRY_DSN=` in an `.env` file switches error tracking off. Invalid settings stop the server at start with a message naming each one.

| Variable | Default | What it does |
| --- | --- | --- |
| `DATABASE_URL` | required | Postgres connection URL, `postgresql://user:password@host:5432/dbname`. `postgres://` works too, and so does a Unix socket: `postgresql:///dbname?host=/var/run/postgresql`. The server always connects with psycopg 3, so naming another driver is an error. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`, in any case. Health checks are logged at `DEBUG`. |
| `LOG_FORMAT` | `json` | `json` writes one JSON object per line to stderr. `console` is easier to read during development. |
| `SENTRY_DSN` | unset | Sends the server's unhandled exceptions to Sentry, or to a service that accepts Sentry's SDK, such as GlitchTip. See "Error reports" below. |
| `SENTRY_ENVIRONMENT` | `production` | The environment name on error reports from the server and from the app, for example `staging`. |
| `APP_SENTRY_DSN` | unset | Handed to the app through `GET /api/server-info`. While connected to this server, the app sends its crash reports there; unset, it sends none (decision 0016). Must be `https://`. |

## Running the server

```sh
docker compose up -d --wait db
export DATABASE_URL=postgresql://teimerr:teimerr@localhost:5432/teimerr
uv run teimerr migrate
LOG_FORMAT=console uv run teimerr web
```

`teimerr migrate` brings the database schema up to date. Run it after every upgrade, before `web` starts; running it again changes nothing. `teimerr web` listens on `127.0.0.1:8000`. Inside a container, pass `--host 0.0.0.0`.

## Database

Teimerr needs Postgres 18 or newer with the pgvector extension, for example the `pgvector/pgvector:pg18` image.

- **A direct connection.** Point `DATABASE_URL` at Postgres itself, not at a connection pooler. Every connection starts with a role set in its startup options, which a pooler may drop or share between clients, and live updates (0.5) hold `LISTEN` connections.
- **The login in `DATABASE_URL` owns the schema.** It should own the database. The first `teimerr migrate` installs `vector` and creates two roles without login, `teimerr_app` and `teimerr_system`, which the server switches to while it works (decision 0017). That needs a superuser, or a login with `CREATEROLE` on a server where pgvector is already installed, which is what managed Postgres providers usually give their admin user.
- **Roles belong to the whole Postgres server**, not to one database, so several Teimerr databases on one server share them. If another login created them, the migration stops and prints the `GRANT` for a superuser to run.

## Error reports

With `SENTRY_DSN` set, the server reports exceptions that no handler caught, tagged with the request ID that also appears in its logs and in the `X-Request-ID` response header. Reports leave out:

- request bodies, query strings, cookies, and every header except `Accept`, `Content-Type`, `Content-Length`, `User-Agent` and `X-Request-ID`;
- local variables in stack frames;
- breadcrumbs and log records;
- the messages of database and validation errors, which can quote rows and input.

The server's own error log leaves out those messages too, and keeps their type and stack trace. Errors the server answers on purpose, such as a 404 or a 503 while the database is down, aren't reported.

## Request IDs

Every response carries an `X-Request-ID` header with a new UUIDv7, which also appears in the problem body of an error, on every log line of the request, and on its error report. A client may send its own `X-Request-ID` (up to 128 letters, digits and `._:-`); the server logs it as `client_request_id` next to its own ID.
