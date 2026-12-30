# ADR 0002: owner decisions on control and content

**Status:** accepted by the owner on 2026-12-30.

## 1. The super admin controls everything

Only the super admin assigns roles to staff.

Consequences, implemented in [task 1.2](phase1-owner-control.md):

- The `administrator` role loses `roles.assign`. The service also refuses role changes by anyone but the super admin.
- The super admin may approve their own subscription plans, syllabuses and rights evidence. Every such approval is marked on the record and audited. Other roles still need a second person.
- The super admin's authority does not replace answer checking. A question still needs a recorded validation before publication, from a person or, for AI questions, from the check in section 4.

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

## 4. AI questions publish after an AI check, without a person

Decided on 2026-12-30. The owner's words were "AI can generate base on the original source, compare and verify to ensure accuracy and standard then publish". A candidate in a session must not wait for generation or staff review. This is applied as follows:

- Questions are generated in the background, before anyone needs them.
- The original source is the official syllabus. Topics must be found in its text. Past papers are not used as a source unless they are openly licensed (section 2).
- A different AI provider must reach the same answer and approve the explanation and standard. The server makes the final decision.
- The daily AI limit stays at US$5 for all agents.

Resulting risk: two AI providers can agree on a wrong answer, and no person sees the question first. The [phase 3 record](phase3-ai-questions.md) lists the controls.
