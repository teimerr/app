# 0020. One SECRET_KEY, with every key derived from it

- Status: accepted
- Date: 2026-11-18

## Context

The plan lists a token signing key and a key that encrypts stored credentials as separate secrets. Login also needs a key for the signed flow cookie, and the rate limiter needs one to hash client addresses. Self-hosters set these in `.env`, and an Ed25519 private key or a Fernet key is awkward to generate and paste.

## Decision

- One required setting, `SECRET_KEY`: at least 32 random characters, for example from `openssl rand -base64 32`.
- HKDF-SHA256 derives one 32-byte key per purpose from it: the Ed25519 seed that signs access tokens, the Fernet key for stored credentials (client secrets now, Google tokens in Phase 2), the flow cookie key, and the rate-limit key. Each purpose has its own `info` label, so no key works for another purpose.
- Stored ciphertext records a key version (1 for now), so rotating keys later needs no migration.

## Consequences

- Self-hosters generate one value. Hosted keeps it in the ops repo's secrets.
- Changing `SECRET_KEY` makes stored client secrets unreadable. Nobody can sign in until an admin enters the provider again through `teimerr setup-code`. Access tokens signed with the old key fail, and apps refresh them; refresh tokens are random, not derived, so sessions survive.
- Rotation without that step (old and new keys side by side) arrives with connected accounts in Phase 2, which store tokens that can't be re-entered by hand.
- `teimerr migrate` doesn't need it, so a migration job can run without the secret. `teimerr web` and `teimerr setup-code` refuse to start without it.
