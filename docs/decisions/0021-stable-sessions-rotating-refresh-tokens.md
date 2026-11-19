# 0021. Device sessions keep their ID; refresh tokens rotate in their own table

- Status: accepted
- Date: 2026-11-18

## Context

0.3 gave `device_sessions` a `refresh_hash` and a `family_id`, for one row per refresh token. The plan says every refresh hands out a new refresh token, and a reused old one revokes the device session (RFC 9700 §4.14.2). Recognizing a reused token means keeping every token a session was given, not just the current one. Meanwhile `push_devices` (0.6) points at a session, access tokens name it, and people revoke it from the app, so its ID must not change on every refresh.

## Decision

- A `device_sessions` row is one signed-in device, with a fixed ID. Migration 0002 drops `refresh_hash` and `family_id` from it.
- `refresh_tokens` keeps one row per token a session was given: the hash, and when it was used. The unused one is current.
- A refresh locks the session row, marks the presented token used, and stores a new one, all in one transaction.
- A used token that comes back revokes the session. The exception is a token used less than 10 seconds earlier: that is one client racing itself (two tabs, or a retry), and that request is refused without revoking anything.
- Sessions end after 90 days without a refresh. Used tokens are kept as long, then deleted during the session's next refresh: a device quiet for longer has nothing to come back to.
- The API also checks on every request that the access token's session is still active, so revoking a session or deleting the account works at once, not after up to 15 minutes.

## Consequences

- One indexed lookup per API request, for immediate revocation.
- `refresh_tokens` grows with use: one row per refresh, at most one per 15 minutes of use per device, kept 90 days.
- A thief who refreshes twice within 10 seconds of the legitimate client's last refresh isn't caught. The thief needs the current token for that, and the next legitimate refresh then fails, which signs the device out.
- Apps should still send one refresh at a time; the app skeleton (0.7) has to.
