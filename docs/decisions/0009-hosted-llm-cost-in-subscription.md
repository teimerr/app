# 0009. Hosted LLM cost is included in the subscription

- Status: accepted
- Date: 2026-11-18

## Context

Teimerr uses an LLM, through Pydantic AI with a choice of provider, to turn free text into tasks. Provider and model come from instance settings, and self-hosters want their own provider, including local models. On the hosted service someone has to pay for the tokens. Selling the subscription inside the store apps would mean in-app purchase and the store's cut, so the apps are free with no purchase flow and the hosted subscription is sold on the web.

## Decision

On the hosted instance, LLM cost is included in the subscription and limited by quotas. Self-hosted instances use the instance-wide provider key from `.env`.

## Consequences

- Every LLM call goes through one wrapper that writes an `agent_runs` row with provider, model, input and output tokens, cost (from a price table in settings), latency and status. Cost is tracked from the first call.
- `check_quota(user_id, kind)` always says yes until billing exists (Phase 7). The actual quotas are set then.
- Billing code lives in this repo behind `BILLING_ENABLED`, off by default. The core asks one entitlement function, which always answers "unlimited" when self-hosted.
- Rules on linking out from the apps to a web checkout vary by region. Check them before launch.
