# Releases

A release is a server version: the image `ghcr.io/teimerr/teimerr:<version>` and a GitHub release whose notes start with the API versions it serves and the oldest app it works with (decision 0032). Between releases, every push to main publishes `edge` and `sha-<7 characters>`, which report `<version>+g<sha>`.

## Making one

1. Open a pull request that:
   - sets `version` in `apps/server/pyproject.toml` and runs `uv lock`, which records it;
   - sets `TEIMERR_VERSION` in `deploy/compose/.env.example` to the same version, so self-hosters who take the files from the release run its image;
   - sets `ref=v<version>` in `deploy/compose/README.md`'s install step, so they take the files from it;
   - adds `docs/releases/<version>.md`: what changed for people running a server, anything to do before or after upgrading, and settings that are new or changed.
2. Merge it, then tag the merge commit on main and push the tag:

   ```sh
   git tag v<version> && git push origin v<version>
   ```

3. The release workflow (`.github/workflows/release.yml`) checks that the tag, the pyproject version, `.env.example`, the README's install step and the notes agree and that CI passed on the commit on main. It runs the release build as the self-host stack (`scripts/compose-smoke-test.sh`), then publishes the image for amd64 and arm64 and the GitHub release. The notes' first line is `teimerr --version` from the published image.

## What a release promises

- **Migrations work with the previous release's code** (decision 0034). A change the old code can't live with takes two releases.
- **Going back isn't supported.** `teimerr migrate` refuses a database that a newer release migrated; the way back is a backup.
- **The API only grows.** A release raises `MIN_APP_VERSION` only when it stops working with older apps, and its notes say so.
