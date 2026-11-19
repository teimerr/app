# 0029. The app reads the event stream with streaming fetch

- Status: accepted
- Date: 2026-11-19

## Context

The event stream (0024) is server-sent events behind a bearer token. The browser's `EventSource` can't send an Authorization header, and React Native has no `EventSource`. The plan named `react-native-sse` for phones and a fetch-based client for the web. `react-native-sse` (last released March 2024) reads the stream through XMLHttpRequest, whose response text keeps growing for as long as the stream is open, which for this stream is the whole session.

## Decision

- One client on every platform: `fetch` with a streaming body (`expo/fetch` on phones, the browser's `fetch` on the web), parsed with `eventsource-parser`.
- `ready` refetches everything on screen; `changed` refetches what shows the resource it names. A minute without an event, heartbeats included, counts as a dead stream.
- It reconnects with jittered backoff from 1 to 30 seconds. A 401 refreshes the token first; a refused refresh means the session ended, and the app signs out.
- Phones close the stream while the app is in the background and reopen it, with a refetch, when it returns.

## Consequences

- No memory growth over a long stream, and one code path to test: the e2e tests exercise it on the web.
- It depends on `expo/fetch` streaming, which Expo documents from SDK 52 on.
