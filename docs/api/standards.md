# API Standards

* Base path `/api/v1`; health endpoints at `/health/live`, `/health/ready`; OpenAPI at `/api/v1/openapi.json`
  and Swagger UI at `/docs` (disabled in production unless `EXPOSE_DOCS=true`).
* JSON only; request bodies validated with Pydantic models that **forbid unknown fields**.
* Money: integer `*_kobo` fields plus `currency` (`NGN`).
* Timestamps: ISO-8601 UTC. Identifiers: UUID.
* Pagination: `?page=1&page_size=20` (max 100). Response envelope:
  `{"items": [...], "page": 1, "page_size": 20, "total": 42}`.
* Sorting/filtering: allow-listed `sort` values per endpoint (e.g. `-created_at`, `price_kobo`).
* Correlation: every response carries `X-Request-ID` (client value accepted if it is a safe token).

## Errors
```json
{"error": {"code": "ORDER_NOT_PAYABLE", "message": "Order is not awaiting payment.", "correlation_id": "…", "details": null}}
```
Status codes follow plan §9.10. 404 is returned for resources the caller does not own (no existence leak).

## Authentication
* Browser: `pz_session` cookie (HttpOnly, Secure, SameSite=Lax) + `X-CSRF-Token` header on unsafe methods;
  the `Origin`/`Referer` must match `ALLOWED_ORIGINS`. CSRF token from login response or `GET /auth/csrf`.
* Non-browser clients: `Authorization: Bearer <session token>`.

## Financial mutations
Require `Idempotency-Key: <UUIDv4>`. Same key + same payload → stored response replayed with
`Idempotent-Replayed: true`. Same key + different payload → 409 `IDEMPOTENCY_KEY_REUSED`. Concurrent duplicate →
409 `IDEMPOTENCY_IN_PROGRESS` with `Retry-After`. Missing/malformed → 400 `IDEMPOTENCY_KEY_REQUIRED`.

## Rate limits
429 with `Retry-After`. Defaults: login 10/5 min per IP+email, registration 5/hour per IP, password reset
5/hour, financial mutations 30/min per user, grant creation 20/hour per user.
