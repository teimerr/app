# Teimerr

Teimerr turns what lands on your plate into tasks and schedules them into your calendar. You type or forward something, it decides whether it's a task, fills in the details, avoids duplicates, learns from your corrections, and finds time for it.

It's open source: use the hosted service at `cloud.teimerr.app` or run your own server. The same apps for iOS, Android and the web work with both.

**Status:** early development. Nothing is usable yet.

## Repository

| Path | What |
| --- | --- |
| `apps/server/` | API server and background worker (Python, FastAPI) |
| `apps/app/` | iOS, Android and web app (Expo) |
| `packages/core/` | Shared TypeScript logic |
| `packages/api-client/` | API client generated from the server's OpenAPI spec |
| `deploy/compose/` | Self-hosting with Docker Compose |
| `evals/` | Evaluation of the task extraction |
| `docs/decisions/` | Why things are the way they are |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports go through [SECURITY.md](SECURITY.md).

## License

[GNU AGPL-3.0](LICENSE). Contributions are made under the [CLA](CLA.md).
