# 0013. Playwright end-to-end tests are required

- Status: accepted
- Date: 2026-11-18

## Context

Unit tests cover the server and the pure TypeScript packages, but nothing checks that the app actually starts and that its screens render. The web build is a full client (0006), and it runs in a browser, which Playwright drives well.

## Decision

- Playwright runs against the exported Expo web build (`expo export --platform web`, served by `expo serve`) in two projects: desktop Chrome and a Pixel 7 viewport.
- The e2e job is part of CI. Its result feeds the single `CI passed` check, the one to require in branch protection.
- Every screen needs a spec: `pnpm e2e:coverage` fails when a route file in `apps/app/src/app/` isn't visited by any spec's `page.goto()`. ESLint requires `page.goto()` to take a literal path, so the check can read it.
- Specs use the fixture in `e2e/fixtures.ts`, which fails a test on any browser console error or uncaught exception.
- CI retries a failed test once to record a trace, and still fails the run if the retry passed.

## Consequences

- Once the server can serve the web build (0.7), the e2e job also starts Postgres and the server, and the specs log in and work against a real API.
- Native-only behaviour (push, secure storage, share sheet) isn't covered. A native e2e tool such as Maestro can be added later.
- Branch protection isn't available while the repository is private on GitHub's free plan. Mark `CI passed` as required when the repository goes public.
