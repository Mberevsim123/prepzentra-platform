# Task 1.2: owner control

**Status:** done on branch `examination-practice`, reported with [phase 1](phase1-question-bank.md).

## Problem and solution

The `administrator` role could assign staff roles, and a super admin working alone could not approve a plan or syllabus they had created. The [owner's decisions](adr-0002-owner-decisions.md) change both.

| Rule | Where it is enforced |
| --- | --- |
| Only the super admin assigns or removes roles and creates staff accounts | `roles.assign` permission, and a role check in `identity/service.py` that holds even if another role is granted the permission |
| The super admin may approve their own plans, syllabuses and rights evidence | The three services; self-approvals set `owner_approved` on the record and in the audit event |
| Nobody else may approve their own work | The services, and database checks that refuse a self-approval not marked `owner_approved` |
| The super admin needs no two-factor sign-in, including for plans and evidence | `Principal.mfa_satisfied`, controlled by `SUPER_ADMIN_MFA_EXEMPT` |

Other approval rules still apply to the super admin. For example, a syllabus with no topics cannot be approved.

## Limits

- The database cannot tell who is the super admin. It checks that a self-approval is marked; the application decides who may mark one.
- The super admin's password alone gives full control of the platform.
- The super admin still cannot change their own roles, and the super admin role cannot be granted through the API.

## Migration

`0044` adds `owner_approved` to the three tables, replaces their review checks, and removes `roles.assign` from every role except the super admin. The downgrade stops if any self-approval exists, so that the record of it is not lost.

## Acceptance criteria and tests

`tests/integration/test_owner_control.py` covers:

- all six other staff roles are refused role assignment, role removal and staff creation;
- an administrator given `roles.assign` directly in the database is still refused;
- the super admin, without two-factor sign-in, creates and approves a plan, a syllabus and evidence, and each approval is audited;
- the super admin approving someone else's plan is recorded as an ordinary approval;
- the database refuses an unmarked self-approval on all three tables.

The plan and evidence tests confirm that turning the exemption off restores the two-factor requirement.
