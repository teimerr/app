"""OAuth on authlib, in both roles (decision 0019).

- `server`: Teimerr as the authorization server for its own apps
  (/oauth/authorize, /oauth/token, /oauth/revoke).
- `providers`: Teimerr as the client of a login provider (Google; OIDC and
  Apple in Phase 1).

Only this package imports authlib (test_layering), so the protocol code stays
in one place and the rest of the server never sees authlib's types.
"""
