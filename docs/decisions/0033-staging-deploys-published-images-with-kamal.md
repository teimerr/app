# 0033. Staging deploys the published images with Kamal

- Status: accepted; deploys from the maintainer's laptop are superseded by [0037](0037-staging-deploys-every-published-commit.md)
- Date: 2026-11-19

## Context

The plan runs staging at `staging.teimerr.app` on Hetzner with Kamal, from a private ops repo that deploys the public images by version tag. By default, Kamal builds the image from the checkout it runs in, which would deploy something other than what CI published.

## Decision

- The private ops repo holds Kamal's `deploy.yml`, its hooks and the runbooks. Staging is one Hetzner ARM (CAX) server; the arm64 image fits it.
- `kamal deploy --skip-push --version=sha-<7>` pulls a published image instead of building one.
- Two roles. `web` sits behind kamal-proxy with Let's Encrypt, and the proxy's health check is `/readyz`, which also needs the database to be reachable and migrated. `worker` runs `teimerr worker` without the proxy.
- `TRUSTED_PROXIES` is the `kamal` Docker network, given a fixed subnet by a `docker-setup` hook so the setting can name it.
- kamal-proxy's response buffering is off (`buffering.responses: false`), for the event stream.
- Deploys run from the maintainer's laptop for now. Secrets come into `.kamal/secrets` from the password manager.

## Consequences

- Staging runs exactly the image CI built and published.
- Kamal still wants `builder` and `registry` blocks in `deploy.yml`, even though it doesn't build.
- Not yet checked on a real deploy: whether kamal-proxy's `response_timeout` (30 s by default, "how long to wait for requests to complete") cuts the event stream. If streams end after 30 s, raise it. Also whether Kamal insists on the `service` label (0032).
- Deploying from a laptop needs that laptop and its SSH key. A GitHub Actions workflow in the ops repo can take over later; it needs an SSH key in its secrets and SSH reachable from GitHub's runners.
