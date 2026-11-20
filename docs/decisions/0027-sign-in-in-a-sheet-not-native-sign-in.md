# 0027. Sign-in runs in a browser sheet, not native sign-in

- Status: accepted
- Date: 2026-11-19

## Context

The apps sign in through the server's OAuth endpoints (0019): the provider's own page, such as Google's account chooser, then a redirect back to the app with a one-time code. iOS and Android also offer native sign-in: Apple's sheet on iOS, and Google's account picker on Android (Credential Manager). Those hand the app an ID token directly, without a browser.

## Decision

- The provider's page opens in a sheet over the app: `ASWebAuthenticationSession` on iOS and a Custom Tab on Android (`expo-auth-session`, PKCE). The app never switches to Safari or Chrome, and the sheet closes by itself when the server redirects to `teimerr://auth`.
- The web app goes to the provider in the same tab and comes back to `/auth`.
- Native sign-in is left out (2026-11-19).

## Consequences

- One path for every instance and every provider kind. Native sign-in would need a second way to get tokens on the server (an ID token from the app swapped for a session), with its own security review, and it would work only on Cloud: a native Google or Apple sign-in is tied to the app's own client IDs, which a self-hosted server doesn't have.
- The app can't draw the provider's page itself: Google refuses sign-in inside embedded web views, and on a self-hosted instance the return trip has to pass through that server.
- On iOS, the system asks once whether Teimerr may use the server's address to sign in; that is the price of the sheet.
