# Sprint 2: Catalogue and content

The owner authorized Sprint 2 and deferred staging verification during development. This increment is backend-only. Code review and acceptance remain human responsibilities.

- S2-01: categories, institutions, employers and products with bounded public and administrative endpoints, unique slugs, foreign keys and indexes.
- S2-02: private development quarantine, bounded PDF intake, file versions, rights records and a worker interface for malware scanning and sanitization. Unavailable dependencies fail closed; only trusted worker processing can mark files clean.
- S2-03: draft, review and publish transitions with separate editor and publisher permissions and privileged MFA. Public products require licensed rights and the latest file to be clean and sanitized; changing rights withdraws the product for review.
- S2-04: job publication can be scheduled by a publisher. Public job queries enforce publishing time and expiry even if the worker is delayed.
- S2-05: PostgreSQL full-text search with GIN indexes, bounded pagination, administrative CRUD and public visibility filters for products, jobs and pages.

The local regression suite passed 37 tests with the locked runtime dependencies and isolated PostgreSQL and Redis. A full downgrade to base, fresh upgrade and Alembic drift check passed. The tests exercise permission separation, unscanned-file denial, rights revocation, job scheduling and expiration, public search filtering, database constraints and search indexes. File tests simulate scanner and sanitizer responses; they do not demonstrate a real ClamAV installation, real PDF sanitization, or operating-system isolation. Those deployment integrations and their end-to-end tests remain outstanding. The repository also needs a private S3-compatible storage adapter before deployment; the local filesystem adapter is for development only. See the [development runbook](../runbooks/backend-development.md) for configuration and migration rollback cautions.
