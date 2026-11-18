# 0005. Self-hosted sign-up is invite-only after the first admin

- Status: accepted; the first-start flow is superseded by [0015](0015-login-providers-in-the-ui.md)
- Date: 2026-11-18

## Context

Anyone can run a Teimerr server with Docker Compose. A fresh instance with open sign-up could be claimed by whoever reaches it first. The hosted instance at `cloud.teimerr.app` is a public service that people sign up for.

## Decision

Sign-up is controlled by the `SIGNUP_MODE` instance setting.

- `open` on the hosted instance.
- `invite`, the self-hosted default. The first user to sign up becomes admin. Everyone after that needs an invite link from an admin.
- So that a stranger can't claim a fresh instance, the first sign-up needs a one-time setup code that the server writes to its log on first start.

## Consequences

- Users have a role, `admin` or `member`.
- Admins create invites with `POST /api/v1/admin/invites`, which returns a one-time link valid for 7 days, and can list and revoke them. The app's account screen offers this to admins.
- Invite codes are stored only as hashes. Redemption is rate-limited per IP and runs under the `system` database role, which bypasses row-level security and is kept for a few operations like this one.
- `.env.example` sets `SIGNUP_MODE=invite`, and finishing setup on a new instance means reading the setup code from the server log.
