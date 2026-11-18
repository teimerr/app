# 0015. Login providers are set in the UI, not in the environment

- Status: accepted
- Date: 2026-11-18

## Context

0004 made OAuth clients instance settings, so a self-hoster would put a Google client ID and secret into `.env` and restart. 0005 had the first user type a setup code from the log while signing up with that client. Self-hosters have to create an OAuth client in Google Cloud anyway, for login and later for the calendar connection, and the step that goes wrong is registering the right redirect URI. A page that shows the URI and tests the client on the spot is easier than editing `.env` blind. But once the clients live in the database, a fresh instance has nothing to sign in with.

## Decision

- Login providers (Google, generic OIDC, and Sign in with Apple on hosted) are stored in a `login_providers` table, not in environment settings. Client secrets are encrypted with the instance key.
- On first start, while there are no users, the server writes a one-time setup code and the `/setup` address to its log. `/setup` asks for the code, then for a provider, shows the redirect URI to register, and has the admin sign in through that provider on the same page. The provider is saved only after that sign-in succeeds, and the person who signed in becomes admin.
- Later changes use the same page, opened from the app's admin screen through a signed one-time URL, and are again saved only after a test sign-in.
- If the instance is locked out, `teimerr setup-code` on the server prints a new setup code, which opens the page without signing in. Shell access already means control of the instance.
- The hosted instance and staging are set up the same way.

## Consequences

- This replaces "OAuth clients are instance settings" in 0004 and the first-start flow in 0005. The rest of both stays.
- Environment settings carry no OAuth clients (docs/configuration.md). The instance encryption key is needed from Phase 0, not only from Phase 2.
- `login_providers` holds instance settings, not user data: no `user_id`, readable only by the `system` role.
- Hosted can't configure providers from the ops repo. If that becomes a problem, environment variables can be added later as an override that locks the fields on the page.
