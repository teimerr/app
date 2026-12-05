# 0022. Screens belong to the app; the server's one page shares its theme

- Status: accepted
- Date: 2026-11-18

## Context

Signing in runs in the system browser (RFC 8252), and on a self-hosted instance Google sends the person back only to the server's own https address, so the browser passes through the server. The first draft of 0.4 also had the server render a "Continue with Google" page, the setup screens and an invite page, with a look nobody had designed. Those pages would drift from the app: different code, different styling, nothing tying them together.

## Decision

- The app shows the sign-in choices itself (from `server-info`) and names the chosen one in the authorization request (`login_method`). The server checks it and redirects straight to the provider, so a sign-in shows no server page.
- Errors go back to the app as OAuth errors (`invalid_request`, `access_denied`, `temporarily_unavailable`) whenever the request names a known client and redirect URI.
- When a sign-in expires, the browser returns to the app to show the error. A signed value in the provider state identifies phone sign-ins even after the flow cookie is gone. Other expired callbacks return to the web app on the same server, when it is available.
- The server renders one error page for requests with an unknown client or redirect URI (RFC 6749 §4.1.2.1), expired callbacks with no app to return to, and rate limiting. It has a title, a sentence, and little styling.
- Setup and invite screens are web-app screens, built in Phase 0.7 together with the API they call.
- `packages/core/src/theme.json` holds the font and colors (light and dark) for both. The server ships a copy, built into its page's CSS.

## Consequences

- Checks keep the two in step:
  - app code sets no color or font literals (ESLint);
  - an e2e test reads the font and colors the web app renders and compares them with the theme;
  - a server test requires the copy to equal the source;
  - another server test requires the page's templates to set no colors or fonts of their own.
- `pnpm theme:sync` copies the theme to the server after a change.
- The theme's values are placeholders until the app gets its design; the mechanism is what this decides.
- Until 0.7, setup codes are issued (log, `teimerr setup-code`) but nothing in the browser accepts them yet.
