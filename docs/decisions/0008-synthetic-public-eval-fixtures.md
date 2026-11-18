# 0008. Eval fixtures are synthetic and public

- Status: accepted
- Date: 2026-11-18

## Context

The `evals/` runner checks fixture inputs against expected fields and reports accuracy per field and cost per input. Next to every score it reports the trivial baseline (for manual input, "always a task"), because in 007 that baseline beat a naive classifier. The only real inputs available are 007's, and their content can't be published. Infrastructure and hosted config live in a separate private ops repo. In 007's Jev replays, the "truth" was the agent's own uncorrected decision.

## Decision

All fixtures are synthetic and live publicly in this repo. No real content is committed, and no eval data goes into the ops repo.

- Pattern fixtures copy the shape of real 007 inputs: phrasing, length, language mix, how dates and durations are written. They never copy content: no real names, addresses, email addresses or message text. The 007 data is read locally while writing them and stays out of the repo.
- Edge-case fixtures cover what never happened in real life: a DST change, dates across the year end, "next Friday" written on a Friday, a deadline at midnight in another timezone, several tasks in one input, an input that changes an existing task, a near-duplicate with a different date, German and English mixed, typos, a very long input, and an attempt to steer the agent ("ignore your instructions and…").
- Each fixture records its `now` and timezone, its expected fields, and a tag (`pattern` or `edge`), so reports show both groups.
- An LLM may draft variations, but every expected value is checked by hand before a fixture is added.

## Consequences

- Hand-checked expected values avoid grading the agent against its own decisions, the problem 007's Jev replays had.
- The runner costs money, so it stays out of CI. Run it before any prompt or model change. CI agent tests use Pydantic AI's test models, with no network calls.
