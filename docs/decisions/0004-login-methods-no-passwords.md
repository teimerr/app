# 0004. Login with Google, Apple or OIDC, no local passwords

- Status: accepted; where OAuth clients are configured is superseded by [0015](0015-login-providers-in-the-ui.md), and the library use by [0019](0019-authlib-for-both-oauth-roles.md)
- Date: 2026-11-18

## Context

The backend runs its own OAuth login flow (authorization code with PKCE) for its first-party apps, because native apps need tokens, not cookies. Limiting it to first-party apps keeps it manageable to own. Login asks only for identity; calendar access is a separate connection added on top (0012). The App Store requires an app that offers Google sign-in to also offer Sign in with Apple or an equivalent private login.

## Decision

- The hosted instance offers Google and Sign in with Apple.
- Self-hosted instances offer Google and generic OIDC.
- No instance has local passwords.

Google comes first, in Phase 0 (the walking skeleton). Phase 1 adds Sign in with Apple on hosted, before the first external TestFlight, and generic OIDC for self-hosters.

## Consequences

- `auth_identities` stores each login as a provider (`google`, `apple` or `oidc`) and the provider's subject, unique per pair.
- `GET /api/server-info` lists the login methods an instance offers. The app checks it before starting login.
- OAuth clients are instance settings. Self-hosters use their own Google Cloud project.
- The login code uses authlib/joserfc for JWTs and for checking Google ID tokens, with no hand-written token code. The login endpoints are rate-limited per IP, and the login PR gets a security review before merge.
- A user who signs in with Apple may have no Google account, but from Phase 2 every user needs a working Google connection. How to handle those users is still open (see 0012).
