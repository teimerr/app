# 0030. Setup tests the new login provider through an ordinary sign-in

- Status: accepted
- Date: 2026-11-19

## Context

The setup screen (0015, 0022) takes a setup code and a login provider's client, and saves the provider only after someone signs in through it. The screen is part of the web app, so it calls an API rather than posting forms to the server. The test sign-in has to leave for the provider and come back, and on a new server the person who comes back is the first admin, who should then be signed in.

## Decision

- `POST /api/v1/setup/code` checks a code and returns what to set up: the provider kinds and the redirect URI to register.
- `PUT /api/v1/setup/provider` keeps the provider to test on the setup code's row, its secret encrypted with the instance key. Nothing changes for sign-ins yet.
- The test sign-in is an ordinary sign-in of the web app (PKCE, `/oauth/authorize`) that names the code: `setup_code`. The server then uses the provider kept with the code instead of a saved one, and only for the web client.
- Coming back, the server saves the provider, uses up the code, settles who is admin, clears the copy on the code's row, and signs the web app in as the person who tested it if they have an account here. Otherwise the web app gets an OAuth error that says the provider is saved.
- The code is the only credential of these endpoints: no session, a tight per-address rate limit, and the code is sent again with every call.

## Consequences

- No second sign-in path on the server: setup reuses the authorization server, its checks and its one-time codes. A new server's admin is signed in when setup finishes.
- Whoever holds a valid code can set the provider and, on a new server or with a `teimerr setup-code` code, become admin; that was already so (0015).
- An admin's link signs in a known person only, so testing with someone else's Google account gives that account nothing.
