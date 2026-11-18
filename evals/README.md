# Evals

The eval runner and its synthetic fixtures for the task extraction arrive in Phase 1 (1.4). Fixtures are synthetic and public: they copy the shape of real inputs, never their content ([decision 0008](../docs/decisions/0008-synthetic-public-eval-fixtures.md)).

Evals call a real model and cost money, so they run by hand before any prompt or model change, not in CI.
