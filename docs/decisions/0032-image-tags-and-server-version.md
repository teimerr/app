# 0032. Images are tagged per commit and per release; the version comes from pyproject

- Status: accepted
- Date: 2026-11-19

## Context

The plan publishes images to GHCR: a semver tag per release and `edge` on every push to main. Kamal names containers after the tag it deploys and rolls back to an earlier tag, so a moving tag like `edge` gives it nothing to roll back to. `GET /api/server-info` reports the server's version from the `teimerr-server` package metadata, which is `0.0.0` today. Release notes have to pair each server version with its API version and minimum app version.

## Decision

- The image is `ghcr.io/teimerr/teimerr`, labeled `service=teimerr` (Kamal adds that label to images it builds and checks it on images it pulls).
- Pushes to `main`, once the `CI passed` job succeeds: `edge` and `sha-<7 characters>`, for amd64 and arm64. Staging deploys the `sha-` tags.
- A `v*` git tag publishes the release's semver tag.
- Pull requests build the amd64 image without pushing it and run the Compose smoke test against it.
- A release starts with a pull request that sets the version in `apps/server/pyproject.toml` and adds the release notes. The release workflow fails when the git tag and that version differ. Images built from `main` report `<version>+g<sha>`.

## Consequences

- Every deployed version can be traced to a commit, and Kamal can roll back to any earlier `sha-` tag.
- The version lives in one file; nothing derives it from git at runtime.
- Multi-arch builds run only on `main` and tags, so pull requests stay fast but don't catch an arm64-only break.
