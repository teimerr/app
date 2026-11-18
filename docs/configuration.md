# Server configuration

The server reads its settings from environment variables when it starts. They describe the instance only: per-user preferences live in the database. Login providers (Google, OIDC) aren't environment settings either: an admin enters them on the server's setup page (decision 0015).

An empty value counts as unset, so `SENTRY_DSN=` in an `.env` file switches error tracking off. Invalid settings stop the server at start with a message naming each one.

| Variable | Default | What it does |
| --- | --- | --- |
| `DATABASE_URL` | required | Postgres connection URL, `postgresql://user:password@host:5432/dbname`. `postgres://` works too. The server always connects with psycopg 3, so naming another driver is an error. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. Health checks are logged at `DEBUG`. |
| `LOG_FORMAT` | `json` | `json` writes one JSON object per line to stderr. `console` is easier to read during development. |
| `SENTRY_DSN` | unset | Sends the server's unhandled exceptions to Sentry, or to a service that accepts Sentry's SDK, such as GlitchTip. See "Error reports" below. |
| `SENTRY_ENVIRONMENT` | `production` | The environment name on error reports from the server and from the app, for example `staging`. |
| `APP_SENTRY_DSN` | unset | Handed to the app through `GET /api/server-info`. While connected to this server, the app sends its crash reports there; unset, it sends none (decision 0016). Must be `https://`. |

## Running the server

```sh
docker compose up -d --wait db
DATABASE_URL=postgresql://teimerr:teimerr@localhost:5432/teimerr LOG_FORMAT=console uv run teimerr web
```

`teimerr web` listens on `127.0.0.1:8000`. Inside a container, pass `--host 0.0.0.0`.

## Error reports

With `SENTRY_DSN` set, the server reports exceptions that no handler caught, tagged with the request ID that also appears in its logs and in the `X-Request-ID` response header. Reports leave out:

- request bodies, query strings, cookies, and every header except `Accept`, `Content-Type`, `Content-Length`, `User-Agent` and `X-Request-ID`;
- local variables in stack frames;
- breadcrumbs and log records;
- the messages of database and validation errors, which can quote rows and input.

Errors the server answers on purpose, such as a 404 or a 503 while the database is down, aren't reported.
