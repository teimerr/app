# 0037. Staging deploys every published commit from the ops repo's workflow

- Status: accepted
- Date: 2026-12-05

## Context

Decision 0033 left deploys on the maintainer's laptop, so staging changed only when someone deployed by hand. On 2026-12-04 it still ran the 0.1.0 release while main had moved on. 0033 named the next step: a GitHub Actions workflow in the ops repo, with an SSH key in its secrets and SSH reachable from GitHub's runners. The server's firewall already allows SSH from anywhere.

## Decision

- The ops repo's "Deploy staging" workflow runs the same `bin/deploy` as a laptop does, so it only deploys a commit on main whose "Publish image" job succeeded.
- This repository's CI starts the workflow for every commit on main, from a `deploy-staging` job after `publish`. It can't start it from inside `publish`, because `bin/deploy` checks that job's result. The token it uses, `STAGING_DEPLOY_TOKEN`, can only run the ops repo's workflows: it has Actions write permission there and nothing else.
- The workflow skips a commit that isn't newer than the one `/api/server-info` reports, so runs that finish out of order never deploy an older commit. Started by hand, it deploys any commit, including the one already running.
- It reads the ops repo's secrets from Google Secret Manager through Workload Identity Federation, which admits only that workflow file on main. It connects with an SSH key of its own and accepts only the server's pinned host key.

## Consequences

- Each merge reaches staging minutes after its image is published, and its migrations run first (0034). A broken merge breaks staging with nobody watching; the failed run and Sentry's uptime monitor are the signals.
- The ops repo reads this repository's commits and check runs with its own `GITHUB_TOKEN`, which only works while this repository is public. Making it private again needs a read token in the ops repo.
- `STAGING_DEPLOY_TOKEN` is a fine-grained personal access token and expires. When it does, the `deploy-staging` job fails on main until the token is replaced.
- Deploying from a laptop still works, and Kamal's lock keeps the two from overlapping.
