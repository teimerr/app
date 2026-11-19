# 0019. authlib handles both OAuth roles

- Status: accepted
- Date: 2026-11-18

## Context

Login has two OAuth roles. Teimerr is the client of a login provider (Google now; OIDC and Sign in with Apple in Phase 1), and the authorization server for its own apps (0004). 0004 named authlib/joserfc only for JWTs and Google ID tokens, which would leave both flows hand-written. authlib 1.9 covers both roles, but ships server integrations only for Flask and Django, and its server calls its storage hooks synchronously, while this server allows no sync database access. Its own `authlib.jose` is deprecated in favour of joserfc.

## Decision

- **Client role:** authlib's Starlette client does discovery, `state`, `nonce`, PKCE, the code exchange and the ID token checks for every provider. The client is built from the `login_providers` row on each sign-in, since an admin can change it while the server runs. Its state lives in a signed flow cookie that only the login and setup pages use.
- **Server role:** authlib's `AuthorizationServer` core with the authorization code grant (PKCE required, S256 only), refresh tokens with a new one on every use, revocation (RFC 7009) and the `iss` parameter (RFC 9207). `teimerr.web.oauth.server` is the Starlette adapter.
- **Async bridge:** each authlib call runs in a worker thread inside one `teimerr_system` transaction; its hooks run their queries back on the event loop with `anyio.from_thread.run`.
- **joserfc** signs and checks JWTs directly.
- Only `teimerr.web.oauth` imports authlib.
- The OAuth endpoints and the login, setup and invite pages sit outside `/api/v1` and the OpenAPI spec. RFC 6749 and RFC 7009 fix the endpoints' shape, and their errors are OAuth errors, not problem objects.

## Consequences

- No hand-written protocol code: the adapter supplies storage, clients and the HTTP plumbing. Tests drive every flow end to end against a fake provider.
- One transaction per authlib call means a refresh's lookup, rotation and reuse check commit together, and the lookup's row lock serializes concurrent refreshes.
- Each authlib call holds a worker thread for its duration (anyio's pool, 40 by default). Login traffic is light.
- authlib's typeshed stubs are for 1.6 and partly untyped, so pyright's unknown-type checks are relaxed in `teimerr.web.oauth` only. `test_layering` keeps authlib out of every other package, and `test_api_contract` lists the routes outside the API.
- This replaces "authlib/joserfc for JWTs and for checking Google ID tokens" in 0004.
