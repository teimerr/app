# 0025. A push token belongs to one device session

- Status: accepted
- Date: 2026-11-19

## Context

A phone gets an Expo push token from `expo-notifications` and registers it with the server, which sends notifications to it. Notifications carry task titles. A token stays the same while the app is installed, whoever signs in. If a person signs out while offline, the server never hears of it, and their session lives on until it expires (90 days). When someone else then signs in on the same phone and registers the same token, the server would hold it for both accounts, and the first account's task titles would show up on the second person's phone.

## Decision

- A token belongs to one device session: `push_devices` is unique on `session_id` and on `expo_token`.
- Registering a token that another session holds moves it to the registering session, even when that session belongs to another user. Moving reaches another user's row, so registration runs as `teimerr_system`; `teimerr_app` may only read and delete tokens.
- Signing a session out deletes its token. Sending skips sessions that have expired.
- The platform comes from the session's client, not from the request. A web session can't register a token.

## Consequences

- One phone gets the notifications of the account that registered last, which is the account signed in on it.
- Someone who learns another person's token can move it to their own account: that person's phone then gets the taker's notifications and stops getting their own. A token is only on the phone and the server; Expo's own rules already let anyone holding a token push to it (enhanced push security is off for self-hosted servers).
- Registration joins the short list of `teimerr_system` work: fan-out jobs, housekeeping, login lookup, invite redemption and push token registration.
