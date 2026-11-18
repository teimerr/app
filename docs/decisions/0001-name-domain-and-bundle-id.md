# 0001. Name, domain and bundle ID

- Status: accepted
- Date: 2026-11-18

## Context

Teimerr rebuilds 007, an earlier single-user task agent, as a multi-user open-source app: native iOS and Android apps plus a web app, working against the paid hosted backend or a self-hosted one. Some identifiers can't change once the apps ship. The iOS bundle ID and Android package are permanent once published, and the hosted server's address is the app's default. Google's app verification checks the homepage, privacy policy and terms on the product's domain.

## Decision

The product is called Teimerr and uses the owned domain `teimerr.app`.

| What | Value |
|---|---|
| Homepage, privacy policy, terms | `teimerr.app` |
| Hosted instance: web app, API and login on one origin | `cloud.teimerr.app` |
| Staging | `staging.teimerr.app` |
| iOS bundle ID and Android package | `app.teimerr` |
| URL scheme for login and connect redirects | `teimerr://` |
| Calendar the app creates in Google | "Teimerr" (see 0012) |
| GitHub and Expo organizations | `teimerr` |

## Consequences

- The bundle ID comes from the domain, so it doesn't depend on a company name, and forming a company later (0002) renames nothing.
- `cloud.teimerr.app` stays fixed once the apps ship, because it is their default server address. It has the same single-origin layout as a self-hosted server.
- The GitHub and Expo organizations are free and need no company. Creating them now means the repo and the Expo project never have to move.
