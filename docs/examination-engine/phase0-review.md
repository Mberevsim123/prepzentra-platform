# Review of Phase 0 tasks 1–3

Review date: 2026-12-21. This is a historical review of tasks 1–3 at that point in time, not the current project status. Subsequently the user approved the architecture direction and three Phase 1 catalogue increments were implemented; see [the current backlog](backlog.md) and [project review](progress-review.md). The baseline at this earlier review was repository revision `9ebd7bc` plus uncommitted examination-engine documentation.

## Completion assessment

| Task | Assessment | Evidence / outstanding work |
| --- | --- | --- |
| 1 — repository assessment | Assessment document and documented scope are complete for review; user authorised continuation. | [Assessment](assessment.md) identifies existing components, integration constraints and gaps. Targeted baseline tests below add evidence, but do not establish that every existing function or production setting has been audited. |
| 2 — research and rights | **Incomplete.** User authorised a threat-model task while these gaps stayed open; this was not approval to treat them as closed. | [Research](research.md), [coverage](research-coverage.md) and [rights register](rights-register.md) document available public sources. Historical objective-paper sets for five to ten years, their authenticity and reuse rights, comprehensive syllabus/admission coverage and specialist review remain unresolved. Some authoritative source access and permissions require external parties; no entitlement or licence has been asserted. |
| 3 — threat model | Design-stage document and proposed security test scenarios exist; **implementation, security validation and approval are not complete**. | [Threat model](threat-model.md) includes boundaries, risks, current exceptions, proposed mitigations and planned tests. No subscription/practice system exists to test those controls. Actual deployed MFA settings, privacy/legal decisions, specific architecture and risk owners require verification. |
| 4 — architecture validation | Design review prepared; acceptance and decisions remain open. | [Architecture validation](architecture-validation.md) assesses options and constraints; [ADR 0001](adr-0001-boundaries.md) remains proposed, not approved. |

This distinction matters: documentation and selected baseline test passes do not mean research, the new controls or the overall feature are complete. No licence, production security assessment or release approval is implied.

## Baseline test run

On 2026-12-21, 20 targeted existing tests passed in 49.72 seconds against a newly initialised, isolated local PostgreSQL cluster at `127.0.0.1:55441` using fake integrations. These tests exercise the **current marketplace**, not future examination subscriptions. The run included verified settlement and receipt, webhook signature/duplicate handling, forged callback, amount/currency mismatch, cross-account access, refund maker-checker, administrative order actions, the super-admin MFA exemption and its disable switch, CSRF/origin checks, administrator finance permissions, and agent memory/knowledge isolation.

From `backend/`, with a newly created disposable database configured as `TEST_DATABASE_URL`, the command was:

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_commerce_payments.py::test_end_to_end_payment_fulfilment_and_receipt \
  tests/integration/test_commerce_payments.py::test_webhook_signature_and_duplicates \
  tests/integration/test_commerce_payments.py::test_forged_callback_does_not_confirm \
  tests/integration/test_commerce_payments.py::test_incorrect_amount_and_currency_rejected \
  tests/integration/test_commerce_payments.py::test_cross_account_access_rejected \
  tests/integration/test_commerce_payments.py::test_refund_maker_checker_and_completion \
  tests/integration/test_admin_order_actions.py \
  tests/integration/test_super_admin_mfa_exemption.py \
  tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin \
  tests/security/test_permission_matrix.py::test_administrator_has_no_financial_authority \
  tests/integration/test_agents_platform.py::test_memory_is_isolated_per_user_and_poisoning_is_refused \
  tests/integration/test_agents_platform.py::test_knowledge_retrieval_respects_visibility_and_permissions
```

**Destructive test setup:** [conftest.py](../../backend/tests/conftest.py) drops and recreates the configured database's public schema. The command is reproducible only after provisioning a **new disposable database**; never replace that URL with a development, staging or production database. The temporary cluster was stopped after testing. No real Paystack request, live infrastructure test or actual Google/AI provider call was performed.

These passing tests substantiate the existing manual-order and MFA-exemption paths as intended behaviour in the test environment. They do not decide whether those paths are appropriate for exam subscriptions, and do not prove the production configuration. Concurrency, expiry, answer leakage, scraping, privacy, subscription isolation and worker crash behaviour for the proposed engine remain untested and blocked on implementation and agreed acceptance criteria.

## Documentation validation

Run `python3 docs/examination-engine/check_docs.py` from the repository root. It checks local Markdown link targets and trailing whitespace, not remote link availability, anchors, legal validity or factual accuracy. Research documents distinguish direct source checks, search-index evidence and unresolved source access. The earlier NECO timetable checks are recorded in [testing.md](testing.md).

## Outstanding decisions and next steps

Do not mark Phase 0 or the full feature complete. Resolve and document the source/rights and privacy/legal gaps; approve the scope for prepaid/refund/manual settlement and administrative MFA; validate the architecture separately; then implement and test one solution at a time as instructed. A decision to proceed to architecture review does not waive the unresolved release gates.
