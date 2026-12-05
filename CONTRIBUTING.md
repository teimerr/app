# Contributing to Teimerr

Thanks for helping. This file covers setup, the checks your change has to pass, and the contributor license agreement.

## Setup

You need Node 24.3 or newer, [pnpm](https://pnpm.io/installation) 12, [uv](https://docs.astral.sh/uv/) and Docker.

```sh
uv sync                          # Python 3.14 and the server's dependencies
pnpm install                     # app and TypeScript packages
docker compose up -d --wait db   # Postgres 18 + pgvector for the tests and the server
```

## Running the app

For day-to-day web development, run this from the repository root:

```sh
pnpm dev
```

Open `http://localhost:8081`, choose **Sign in with Google**, and continue as the prefilled `dev` account. It has admin access on the local test instance. Expo updates the browser when you edit the frontend. The API uses a separate test database that is discarded when you stop the command with Ctrl+C. If you change the Python code, restart the command.

To run on another port, use `pnpm dev --port 8084`.

To try the production web build with a persistent database and a real provider, build the web app and let the server serve it on the same origin:

```sh
pnpm --filter @teimerr/app web:export
WEB_APP_DIR=$PWD/apps/app/dist LOG_FORMAT=console uv run teimerr web   # see docs/configuration.md
```

Then open `http://localhost:8000`. On first start, the log prints a setup code for `/setup`.

On phones, the app runs as a development build, never in Expo Go, which can't return from sign-in and lacks MMKV and push. `pnpm --filter @teimerr/app exec expo run:ios` builds for the iOS Simulator; for a real Android phone, follow [docs/testing-on-android.md](docs/testing-on-android.md).

## Checks

CI runs these on every pull request, and all of them have to pass:

```sh
uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run pytest
pnpm lint && pnpm typecheck && pnpm test
pnpm e2e:coverage && pnpm e2e   # needs the database: the web build runs against a real server
```

On top of that, CI checks that `packages/api-client` matches the server's OpenAPI spec (run `pnpm api:generate` after changing the API and commit the result) and that the spec has no breaking changes compared with `main`.

## Pull requests

- Keep each pull request to one reviewable change, with tests.
- Every screen in the app needs a Playwright spec under `apps/app/e2e/` that visits it. `pnpm e2e:coverage` tells you which ones are missing.
- When you fix a bug, fix its cause rather than the symptom, and add a check that would have caught it: a lint rule, a type or a test. [CLAUDE.md](CLAUDE.md) explains where these go; it holds the project's architecture rules for people and coding agents alike.
- Larger changes start with a short design note in an issue, so we can agree on the approach before you write the code.

## Contributor license agreement

Before your first pull request can be merged, you sign the [CLA](CLA.md) by commenting on the pull request:

> I have read the CLA Document and I hereby sign the CLA

A bot asks you to do this and records your signature. You sign once, for all your future contributions. The CLA lets the project ship the app in the App Store and Google Play, whose terms conflict with GPL-family licenses for code the publisher doesn't hold the rights to. The reasoning is in [decision 0003](docs/decisions/0003-agpl-license-with-cla.md).

## License

Teimerr is licensed under the [GNU Affero General Public License v3.0](LICENSE).

## Security issues

Please don't open public issues for vulnerabilities. See [SECURITY.md](SECURITY.md).
