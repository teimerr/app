# Self-hosting with Docker Compose

This folder runs your own Teimerr server: Postgres with pgvector, a one-shot `migrate`, `web` (the API and the web app), `worker` (background jobs), and Caddy, which gets the HTTPS certificate. The server image is `ghcr.io/teimerr/teimerr`, for amd64 and arm64.

For local development, use `compose.yaml` in the repository root instead, which only starts Postgres.

## What you need

- A Linux server with Docker Engine and its Compose plugin. Idle, the stack uses about 300 MB of memory.
- A domain name whose DNS points at the server, with ports 80 and 443 open (443 over UDP too, for HTTP/3).
- A Google account, to create the OAuth client people sign in with.

## Install

Take the three files from the release you run: its tag goes into `ref` below, and the `.env.example` of a release already names its version in `TEIMERR_VERSION`. The newest release is on the [releases page](https://github.com/teimerr/app/releases).

```sh
mkdir teimerr && cd teimerr
ref=v0.1.0
base=https://raw.githubusercontent.com/teimerr/app/$ref/deploy/compose
curl -fsSL -O "$base/compose.yaml" -O "$base/Caddyfile"
curl -fsSL -o .env "$base/.env.example"
chmod 600 .env
```

Fill in `.env`: set `DOMAIN`, and generate the two secrets:

```sh
sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -base64 32)|; s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 32)|" .env
```

Keep a copy of `.env` somewhere safe. The server derives its keys from `SECRET_KEY`; with a different one, the stored login provider can't be read and an admin has to enter it again.

## First start

```sh
docker compose up -d
docker compose logs web | grep setup_code
```

Compose starts Postgres, runs `migrate`, then starts `web` and `worker`. While the server has no users, `web` logs a setup code at every start, valid for 24 hours. Open `https://<DOMAIN>/setup`, enter the code, and add a Google OAuth client: [docs/configuration.md](../../docs/configuration.md#first-start-and-login-providers) walks through creating one. Setup finishes with you signing in through it, as the server's admin.

With `SIGNUP_MODE=invite`, nobody else can sign up until you send them an invite link from the account screen. In the phone apps, people choose "Use a self-hosted server" and enter `https://<DOMAIN>`.

## Upgrading

Read the release notes first, and take a backup (below). Then set `TEIMERR_VERSION` in `.env` to the new release and run:

```sh
docker compose pull
docker compose up -d
```

`migrate` brings the database up to date before `web` and `worker` start; if it fails, they stay stopped and `docker compose logs migrate` says why. If the release notes mention changes to `compose.yaml` or the `Caddyfile`, download them again from the new tag.

On `TEIMERR_VERSION=edge`, the latest build of main, the same two commands update to it.

### Going back to an older release

Not supported. Each release's migrations work with the code of the release before it, not with older code (decision 0034), so `migrate` refuses a database that a newer release migrated: its log names `database_revision_unknown`, and `web` and `worker` don't start. Go forward again, or restore a backup taken before the upgrade and run the release it came from.

## Locked out

If nobody can sign in any more, say because the Google client was deleted, print a code that opens the setup page:

```sh
docker compose exec web teimerr setup-code
```

It works once, for an hour. Whoever finishes setup with it becomes an admin.

## Backups

The database holds everything else. Dump it, for example every night from cron, and copy the dump off the server:

```sh
docker compose exec -T db pg_dump -U teimerr -Fc teimerr > teimerr-$(date +%F).dump
```

To restore, on this server or a new one with the same `.env`:

```sh
docker compose down
docker volume rm teimerr_db   # deletes the current database
docker compose up -d --wait db
docker compose exec -T db psql -U teimerr -d teimerr -v ON_ERROR_STOP=1 \
  -c 'CREATE ROLE teimerr_app NOLOGIN' \
  -c 'CREATE ROLE teimerr_system NOLOGIN' \
  -c 'CREATE ROLE teimerr_queue NOLOGIN'
docker compose exec -T db pg_restore -U teimerr -d teimerr --no-owner --exit-on-error < teimerr-2026-01-31.dump
docker compose up -d
```

The three roles belong to the Postgres server, not to the database, so a dump leaves them out; the restored tables refer to them. Restore with the release the dump came from or a newer one: `migrate` brings an older dump up to date.

## Settings

Compose passes the server `DOMAIN` (as `BASE_URL`), `SECRET_KEY`, the database's address, `SIGNUP_MODE`, `SENTRY_DSN`, `APP_SENTRY_DSN`, and, if you add them to `.env`, `SENTRY_ENVIRONMENT` and `LOG_LEVEL`. [docs/configuration.md](../../docs/configuration.md) describes each one.

`TRUSTED_PROXIES` is the Compose network's subnet, `10.213.0.0/24`, where Caddy is, so the server sees each client's own address, which its rate limits count by. If that subnet collides with a network on your server, change `x-subnet` at the top of `compose.yaml`.

The Compose network has no IPv6, so Docker hands connections that reach your server over IPv6 to Caddy through its own proxy, from the network's gateway. Caddy then can't see those clients' addresses, and they share one rate limit, which phones on IPv6 mobile networks can use up. If your server has IPv6, give the network an IPv6 subnet too: add `enable_ipv6: true` under `networks: default:` and a second entry under `ipam: config:`, such as `- subnet: fd13:2130::/64`.

Behind a reverse proxy of your own instead of Caddy: remove the `caddy` service, publish port 8000 of `web` to your proxy (`127.0.0.1:8000:8000` for one on the same machine), and make sure `TRUSTED_PROXIES` in `compose.yaml` covers the address the proxy's requests arrive from. The proxy must set `X-Forwarded-For` and `X-Forwarded-Proto`, and pass `/api/v1/events` on without buffering it, for live updates.
