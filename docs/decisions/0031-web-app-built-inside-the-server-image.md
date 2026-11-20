# 0031. The web app is built inside the server image

- Status: accepted
- Date: 2026-11-19

## Context

The plan ships one image with three commands (`web`, `worker`, `migrate`) for amd64 and arm64. The server serves the web app from `WEB_APP_DIR` (0006), and a fresh instance needs the web app's `/setup` screen before anyone can sign in. The web build has no build-time settings: it finds its server through its own origin and its crash-report address through `server-info`, so one build works for every instance. Alternatives were exporting the web app in CI and copying `dist/` into the image, or a second image that serves `dist/` behind the proxy.

## Decision

- A multi-stage Dockerfile. A Node stage runs `pnpm install --frozen-lockfile` and `pnpm --filter @teimerr/app web:export`. A Python stage installs the server with uv. The final stage is `python:3.14-slim` with the venv on `PATH`, `dist/` at `/app/web`, `WEB_APP_DIR=/app/web`, and a non-root user.
- The Node stage runs on `--platform=$BUILDPLATFORM`: the export is the same on every architecture, so it runs once, natively. Only the Python stage runs per architecture.
- No `ENTRYPOINT`. The default command is `teimerr web --host 0.0.0.0`; Compose and Kamal pass `teimerr worker` and `teimerr migrate`.

## Consequences

- `docker build` from a clean checkout gives the whole product, for CI, self-hosters and contributors alike. Exporting in CI first would leave a plain `docker build` with a broken image.
- The build context is the whole workspace, so `.dockerignore` has to keep `node_modules`, `.venv` and caches out, and builds are slower than copying a prebuilt `dist/`.
- The arm64 Python stage runs under QEMU. It mostly installs wheels; if it gets slow, build each architecture on a native runner and merge the manifests.
- A separate web image was rejected: it breaks the one image, and it would move the CSP and the single-page fallback out of `web_app.py` and the web app off the server's origin, which its sign-in needs.
