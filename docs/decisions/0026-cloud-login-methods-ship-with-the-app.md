# 0026. Cloud's login methods ship with the app; server-info stays in charge

- Status: accepted
- Date: 2026-11-19

## Context

The phone apps open on Teimerr Cloud. Its login methods come from `GET /api/server-info`, and waiting for that request before drawing anything shows a blank or spinning first screen, worst on a slow network. But the methods are the server's to decide: Cloud adds Sign in with Apple in Phase 1, and may drop a method.

## Decision

- `CLOUD_LOGIN_METHODS` in `@teimerr/core`, next to `DEFAULT_SERVER_URL`, lists Cloud's methods as the app ships: Google now, Apple from Phase 1.
- The sign-in screen draws those buttons at once and fetches Cloud's `server-info` as it opens. When the answer arrives, its list replaces the shipped one.
- A tap waits for that answer (a spinner in the tapped button, its label kept), checks the app and API versions, checks that the server still offers the method, and only then opens the provider.
- Self-hosted servers and the web app get no shipped list: they show only what their `server-info` says.

## Consequences

- The shipped list only saves a blank first screen. It never decides what a server accepts: a method Cloud dropped disappears once `server-info` arrives, and a tap on it before then gets an error instead of a sign-in.
- Adding a method to Cloud needs an app release only for the first screen to show it at once; older apps show it once `server-info` arrives.
