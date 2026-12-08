# Coding Standards

1. Python 3.12+, type hints everywhere, `ruff` (lint + import order) must pass; `mypy` advisory.
2. Routers are thin: validate, resolve dependencies, call one service function, shape the response.
3. Services own transactions (`db.commit()`), business rules and event emission. Never hold a row lock
   across a network call.
4. Repositories/models hold queries; use ORM/bound parameters only — no string-built SQL with user input.
5. Every protected route declares its permission via `require_permission(...)`; ownership checks live in
   `policies.py`. Deny by default.
6. Request schemas use `StrictModel` (`extra="forbid"`). Response schemas are explicit — never return ORM rows.
7. Money is `int` kobo. Time is `utcnow()` from `app.core.time`.
8. Domain events go through `app.events.outbox.emit()` inside the same transaction as the state change.
9. Never log secrets, tokens, passwords or card data; use structured `log.info("event", key=value)`.
10. Every feature ships with unit/integration tests; financial changes with concurrency tests on PostgreSQL.
11. Branches: `feature/*`, `fix/*`, `security/*`; PR + CI + human review (Simon) before merge.
12. AI-generated code is reviewed by a human and must pass CI like any other change.
