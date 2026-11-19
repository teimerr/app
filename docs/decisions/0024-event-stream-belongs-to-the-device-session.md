# 0024. The event stream belongs to the device session

- Status: accepted
- Date: 2026-11-18

## Context

Apps learn about changes through `GET /api/v1/events`, a stream of server-sent events. It opens with a bearer access token, which is valid for 15 minutes. A token can't be handed to a stream that is already open, and making apps reconnect every 15 minutes would cost a full refetch each time. Changes come from any web process or worker, through Postgres NOTIFY, which each web process receives on one LISTEN connection.

## Decision

- The token is checked once, when the stream opens. From then on the stream belongs to the token's device session and stays open until the session is revoked, expires, or is deleted with the account.
- Revoking a session and deleting an account send a NOTIFY, and every web process closes that session's or that account's streams. The user's other streams hear that their list of sessions changed.
- A stream closes by itself when its session expires, unless the device refreshed its tokens in the meantime.
- The first event, `ready`, is sent once the stream is registered with a listening connection: changes committed after it all arrive, so the app refetches on `ready`.
- When a process loses its LISTEN connection, it closes all its streams, and opens none until it listens again (503). The apps reconnect and refetch.

## Consequences

- A stolen access token opens a stream that lasts until the session is revoked, not 15 minutes. Revoking the session is the remedy either way, and it closes the stream at once.
- Events carry IDs only; the app fetches the rest through the API, which checks the token on every request.
- `DATABASE_URL` must reach Postgres directly: a pooler in transaction mode drops LISTEN.
