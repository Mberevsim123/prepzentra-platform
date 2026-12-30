# ADR 0002: owner decisions on control and content

**Status:** accepted by the owner on 2026-12-30.

## 1. The super admin controls everything

Only the super admin assigns roles to staff.

Consequences, to be implemented in task 1.2:

- The `administrator` role loses `roles.assign`, which it holds today.
- The super admin may approve their own subscription plans and syllabuses. Every such approval is audited. Other roles still need a second person.
- The super admin's authority does not replace answer checking. A question still needs a recorded validation before publication.

Not yet decided: whether the super admin needs MFA to manage plans and evidence. Those routes require it today, although the super admin is exempt elsewhere.

## 2. Content comes from openly licensed sources

The owner's words were "use open source bodies". This is applied as follows:

- Only material whose licence permits commercial reuse may be stored and shown. The licence, source and attribution are recorded for each item.
- Free to read online is not the same as openly licensed. A JAMB, WAEC or NECO paper on a public website is not usable without a licence or written permission.
- Official syllabuses may be consulted to decide which topics to cover. Their text is not copied without permission.
- Original questions are labelled as original practice, never as past questions.

If no openly licensed past papers are found, the past-question sections launch empty and practice launches with original questions.
