# 0016. App crash reports go to whoever runs the server

- Status: accepted
- Date: 2026-11-18

## Context

The server's errors can go to Sentry (or a compatible service such as GlitchTip) when `SENTRY_DSN` is set. The app needs crash reporting too: without it, JavaScript errors on phones go unseen, and the stores' own crash reports don't show them with source maps. But the app in the stores is one binary for every server. A DSN built into it would send the crash reports of people using a self-hosted server to the hosted service's operator.

## Decision

- The app uses `@sentry/react-native` with no DSN built in.
- `GET /api/server-info` returns `app_error_reporting`: a DSN and an environment name, taken from the server's `APP_SENTRY_DSN` and `SENTRY_ENVIRONMENT`, or `null`. The app sends crash reports only while connected to a server that returns one.
- The hosted instance returns its own. Self-hosters can return theirs or none.
- Reports from both the server and the app leave out user content: no request bodies, query strings, cookies, local variables or breadcrumbs, and no task titles in the app's reports.

## Consequences

- Crashes before the user picks a server go unreported.
- EAS uploads source maps for each build and update, so stack traces point at the TypeScript source (0.7).
- `APP_SENTRY_DSN` must be `https://`, since phones send reports over the internet.
- The hosted privacy policy names Sentry as a processor; hosted uses Sentry's EU region.
