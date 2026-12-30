# ADR 0002: owner decisions on control and content

**Status:** accepted by the owner on 2026-12-30.

## 1. The super admin controls everything

Only the super admin assigns roles to staff.

Consequences, implemented in [task 1.2](phase1-owner-control.md):

- The `administrator` role loses `roles.assign`. The service also refuses role changes by anyone but the super admin.
- The super admin may approve their own subscription plans, syllabuses and rights evidence. Every such approval is marked on the record and audited. Other roles still need a second person.
- The super admin's authority does not replace answer checking. A question still needs a recorded validation before publication.

The super admin does not need two-factor authentication, including for plans and evidence. `SUPER_ADMIN_MFA_EXEMPT=false` restores the requirement. All other staff still need it.

Resulting risk: the super admin's password alone gives full control of the platform, including prices and staff roles.

## 2. Content comes from openly licensed sources

The owner's words were "use open source bodies". This is applied as follows:

- Only material whose licence permits commercial reuse may be stored and shown. The licence, source and attribution are recorded for each item.
- Free to read online is not the same as openly licensed. A JAMB, WAEC or NECO paper on a public website is not usable without a licence or written permission.
- Official syllabuses may be consulted to decide which topics to cover. Their text is not copied without permission.
- Original questions are labelled as original practice, never as past questions.

If no openly licensed past papers are found, the past-question sections launch empty and practice launches with original questions.

## 3. Early renewals add to the current period

Approved on 2026-12-30 with phase 2: a candidate who renews early loses no paid days. The new period starts when the current one ends. The exact rules are in the [phase 2 record](phase2-subscriptions.md).
