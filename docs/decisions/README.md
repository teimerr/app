# Decision records

Each file in this folder records one decision about how Teimerr is built, run or worked on: the context that raised the question, what was decided, and what follows from it. Add a short file whenever such a decision is made, numbered after the last one. Don't rewrite an accepted record to change the decision. A new decision that replaces an old one gets a new number, and the old one's status becomes "superseded by NNNN". Several records refer to 007, the earlier single-user app that Teimerr rebuilds and uses as its behaviour reference.

## Template

Name the file `NNNN-short-kebab-title.md` and keep it to roughly 10 to 30 lines.

```markdown
# NNNN. <Title>

- Status: accepted
- Date: YYYY-MM-DD

## Context
<why the question came up; the facts and constraints>

## Decision
<what was decided, concretely>

## Consequences
<what follows, including costs and things to revisit>
```

## Index

- [0001. Name, domain and bundle ID](0001-name-domain-and-bundle-id.md)
- [0002. Store accounts are individual now and convert to a company later](0002-individual-store-accounts-convert-later.md)
- [0003. AGPL-3.0 license with a CLA](0003-agpl-license-with-cla.md)
- [0004. Login with Google, Apple or OIDC, no local passwords](0004-login-methods-no-passwords.md)
- [0005. Self-hosted sign-up is invite-only after the first admin](0005-invite-only-self-hosted-sign-up.md)
- [0006. The web app is the full Expo web build](0006-expo-web-build-as-web-app.md)
- [0007. No import of 007 data](0007-no-007-data-import.md)
- [0008. Eval fixtures are synthetic and public](0008-synthetic-public-eval-fixtures.md)
- [0009. Hosted LLM cost is included in the subscription](0009-hosted-llm-cost-in-subscription.md)
- [0010. Commute planning returns later as an optional module](0010-commute-planning-later-optional-module.md)
- [0011. Other 007 features: later modules, a Jev trial, or dropped](0011-other-007-features.md)
- [0012. The app owns a Teimerr calendar in Google](0012-app-owned-teimerr-calendar.md)
- [0013. Playwright end-to-end tests are required](0013-playwright-e2e-tests-required.md)
- [0014. Corrections become checks, not prose](0014-corrections-become-checks.md)
- [0015. Login providers are set in the UI, not in the environment](0015-login-providers-in-the-ui.md)
- [0016. App crash reports go to whoever runs the server](0016-app-crash-reports-go-to-the-servers-operator.md)
- [0017. One database login, two runtime roles, and policies for both](0017-database-roles-and-row-level-security.md)
- [0018. Server packages by layer, with a test for the imports](0018-server-packages-by-layer.md)
- [0019. authlib handles both OAuth roles](0019-authlib-for-both-oauth-roles.md)
- [0020. One SECRET_KEY, with every key derived from it](0020-one-secret-key.md)
- [0021. Device sessions keep their ID; refresh tokens rotate in their own table](0021-stable-sessions-rotating-refresh-tokens.md)
- [0022. Screens belong to the app; the server's one page shares its theme](0022-screens-belong-to-the-app.md)
- [0023. The job queue gets its own schema and role; jobs are user jobs or system jobs](0023-job-queue-in-its-own-schema-and-role.md)
- [0024. The event stream belongs to the device session](0024-event-stream-belongs-to-the-device-session.md)
- [0025. A push token belongs to one device session](0025-a-push-token-belongs-to-one-session.md)
- [0026. Cloud's login methods ship with the app; server-info stays in charge](0026-cloud-login-methods-ship-with-the-app.md)
- [0027. Sign-in runs in a browser sheet, not native sign-in](0027-sign-in-in-a-sheet-not-native-sign-in.md)
- [0028. Components from React Native Reusables, styled with NativeWind 4](0028-react-native-reusables-on-nativewind-4.md)
- [0029. The app reads the event stream with streaming fetch](0029-event-stream-over-streaming-fetch.md)
- [0030. Setup tests the new login provider through an ordinary sign-in](0030-setup-tests-the-provider-through-a-sign-in.md)
- [0031. The web app is built inside the server image](0031-web-app-built-inside-the-server-image.md)
- [0032. Images are tagged per commit and per release; the version comes from pyproject](0032-image-tags-and-server-version.md)
- [0033. Staging deploys the published images with Kamal](0033-staging-deploys-published-images-with-kamal.md)
- [0034. Migrations run before the new code starts, and work with the code already running](0034-migrations-run-first-and-work-with-the-running-code.md)
- [0035. Staging runs Postgres on its own server; managed Postgres is chosen before Cloud opens](0035-staging-postgres-on-its-own-server.md)
- [0036. Database backups are nightly dumps to Hetzner Object Storage](0036-backups-are-dumps-to-object-storage.md)
- [0037. Staging deploys every published commit from the ops repo's workflow](0037-staging-deploys-every-published-commit.md)
