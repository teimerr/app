# Self-hosting with Docker Compose

The Compose stack for running your own Teimerr server lives here: Postgres, a one-shot migration, the web and worker processes, and Caddy. It arrives with the packaging work in Phase 0 (0.8); until then there is nothing to run.

For local development, use `compose.yaml` in the repository root, which only starts Postgres.
