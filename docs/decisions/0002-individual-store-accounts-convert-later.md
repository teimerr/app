# 0002. Store accounts are individual now and convert to a company later

- Status: accepted
- Date: 2026-11-18

## Context

Shipping the iOS and Android apps needs an Apple Developer Program membership and a Google Play Console account. No company exists yet. Apple accepts an individual membership without a D-U-N-S number. Google Play accepts a personal account, but a new personal account must run a closed test with 12 testers for 14 days before its first production release.

Both stores allow switching to a company later while keeping the bundle ID, users, ratings and reviews:

- Apple: Developer Program Support converts an individual membership to an organization in place. This needs a registered legal entity (not a sole proprietorship) and its D-U-N-S number. The other route, transferring the app to a new team, changes the Sign in with Apple identifiers, and every user has to be migrated within 60 days of the transfer.
- Google Play: Play Console can change the account type from personal to organization by verifying the organization's website and adding an organization payments profile. The change is one-way. Transferring the app to a new account is the fallback.

## Decision

Publish under the maintainer's individual Apple and Google Play accounts now. Once a company exists, convert both accounts to organizations in place. Avoid transferring the app to a new Apple team.

## Consequences

- Until the conversion, both stores show the individual account holder as the seller, and Apple's EU storefronts show a trader address and phone number on the product page.
- The Play closed test needs 12 testers, so finding them starts during Phase 1 (tasks and LLM capture).
- Apple conversion requests can stall. Keep the support case number.
- `auth_identities.subject` stores each Apple user's `sub`, which a Sign in with Apple migration would need if the app ever did move to another Apple team.
- The domain, the GitHub and Expo organizations, and the Google Cloud project don't depend on the store account type.
- When to form the company is still open. Billing (Phase 7) or the public store launch, whichever comes first, is the natural point: taking payments is when a legal entity matters most, and converting the store accounts then is the in-place switch described above.
