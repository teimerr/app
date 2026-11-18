# 0003. AGPL-3.0 license with a CLA

- Status: accepted
- Date: 2026-11-18

## Context

Teimerr is open source: people either pay for the hosted service or run their own backend. The same code also ships as apps in the App Store and Google Play. The App Store's terms are widely read as incompatible with GPL-family licenses for code the publisher doesn't hold the rights to. For contributions, both a Contributor License Agreement (CLA) and a Developer Certificate of Origin (DCO) were options.

## Decision

The code is licensed under AGPL-3.0, and contributors sign a CLA. The CLA was chosen over a DCO for two reasons:

- It gives the publisher the rights to contributed code, so the AGPL app can ship in the App Store. Signal uses the same setup.
- A CLA can be dropped later, but adding one later needs every past contributor to agree.

The CLA grants rights to the maintainer and their successors, so it passes to a company once one exists (0002).

## Consequences

- The repo has a `LICENSE` file (AGPL-3.0), the CLA in `CLA.md`, and `CONTRIBUTING.md` explaining how to sign it.
- The CLA workflow (CLA Assistant's GitHub Action) runs on pull requests, so every contributor signs the CLA before their code is merged.
- The CLA text should get a legal review before the first outside contribution is merged.
