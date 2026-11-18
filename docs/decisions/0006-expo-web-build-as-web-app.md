# 0006. The web app is the full Expo web build

- Status: accepted
- Date: 2026-11-18

## Context

The client is one Expo (React Native) codebase with Expo Router and TypeScript, targeting iOS, Android and web, so that a single developer maintains one UI codebase. The question was how much of a web app to offer and from when.

## Decision

The web app is the full Expo web build of the same app, built from Phase 0 (the walking skeleton) on. Like the native apps, it works against the hosted backend and any self-hosted one.

## Consequences

- The hosted instance serves the web app, API and login from one origin (`cloud.teimerr.app`). A self-hosted server serves the web build at `/`.
- Some details differ on the web. The web app keeps its refresh token in an httpOnly cookie that only `/oauth/token` receives, and it uses a fetch-based SSE client because the browser's EventSource can't send an auth header.
- Phase 0 is done only when a change made on a phone shows up on the web within about two seconds.
- If the web version suffers, it can become its own Vite app that shares `packages/core` and the generated API client.
