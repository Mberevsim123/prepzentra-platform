"""Operational CLI: `python -m app.cli <command>`.

  seed                         Upsert roles, permissions, agents, examinations and subjects (idempotent; run on every deploy after migrations)
  create-user EMAIL ROLE...    Create a verified staff/customer account; password read from PZ_NEW_PASSWORD or prompt
  drain-outbox                 Process all due outbox events once
  reconcile                    Run payment reconciliation once
  run-scheduled                Run every scheduled job once (cron-friendly)
  worker [--reload]            Run all scheduled jobs continuously in one process (--reload: restart on code changes) (outbox every 5 s, reconciliation…)
  agent-eval [--live]          Run the agent evaluation suite (security gate; --live adds provider tool selection)
  check-config                 Validate configuration for the current APP_ENV and exit non-zero on error
"""

from __future__ import annotations

import asyncio
import getpass
import json
import os
import sys

import app.models  # noqa: F401
from app.core.database import SessionLocal, engine
from app.core.security import password_problems


async def _seed() -> None:
    from app.modules.academic.exam_setup import seed_examinations
    from app.modules.agents.service import seed_agents
    from app.modules.identity.seed import seed_rbac

    try:
        async with engine.begin() as conn:
            await conn.run_sync(seed_rbac)  # seed_rbac is synchronous: it is shared with the Alembic migrations
            await conn.run_sync(seed_agents)
            await conn.run_sync(seed_examinations)
    finally:
        await engine.dispose()
    print("roles, permissions, agents and examinations seeded")


def _create_user(args: list[str]) -> None:
    from app.modules.identity.permissions import ROLES
    from app.modules.identity.service import create_user_with_roles, get_user_by_email, super_admin_exists

    if len(args) < 1:
        sys.exit("usage: create-user EMAIL [ROLE ...]")
    email, roles = args[0], args[1:]
    unknown = [r for r in roles if r not in ROLES]
    if unknown:
        sys.exit(f"unknown roles: {unknown}")
    password = os.environ.get("PZ_NEW_PASSWORD") or getpass.getpass("Password: ")
    problems = password_problems(password, email)
    if problems:
        sys.exit("; ".join(problems))
    async def _create() -> None:
        try:
            async with SessionLocal() as db:
                if await get_user_by_email(db, email):
                    sys.exit("user already exists")
                if "super_admin" in roles and await super_admin_exists(db):
                    sys.exit("a super administrator already exists (there is exactly one, created once)")
                user = await create_user_with_roles(db, email=email, password=password, roles=roles)
                print(f"created {user.email} ({user.id}) roles={sorted(r.name for r in user.roles)}")
        finally:
            await engine.dispose()

    asyncio.run(_create())
    if any(r != "customer" for r in roles):
        print("Privileged account: the user must enrol MFA (POST /api/v1/auth/mfa/enroll) before using admin APIs.")


def _run_worker() -> None:
    from app.workers.runner import run

    asyncio.run(run())


def main(argv: list[str] | None = None) -> None:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "seed":
        asyncio.run(_seed())
    elif cmd == "create-user":
        _create_user(rest)
    elif cmd == "drain-outbox":
        from app.events.outbox import drain
        from app.workers import handlers as _h  # noqa: F401
        from app.workers.tasks import run_job

        print(f"processed {run_job(drain)} events")
    elif cmd == "reconcile":
        from app.workers.tasks import reconcile_payments, run_job

        print(json.dumps(run_job(reconcile_payments)))
    elif cmd == "run-scheduled":
        from app.workers.tasks import SCHEDULE, run_job

        for name, (_, fn) in SCHEDULE.items():
            print(name, run_job(fn))
    elif cmd == "worker":
        if "--reload" in rest:
            # Development: restart the worker whenever backend code or .env changes (like `uvicorn --reload`), so
            # agent tasks never keep running stale code after a patch.
            from pathlib import Path

            from watchfiles import run_process

            root = Path(__file__).resolve().parent.parent
            print("worker: watching app/ and .env for changes")
            run_process(root / "app", root / ".env", target=_run_worker,
                        callback=lambda changes: print(f"worker: {len(changes)} change(s) detected, restarting"))
        else:
            _run_worker()
    elif cmd == "agent-eval":
        # Deterministic security evaluation (CI gate); add --live for the provider tool-selection evaluation.
        import app.models  # noqa: F401
        from app.modules.agents.evals import run_security_eval, run_tool_selection_eval

        results = [run_security_eval()]
        if "--live" in rest:
            from app.workers.tasks import run_job

            results.append(run_job(run_tool_selection_eval))
        for r in results:
            print(json.dumps({"eval": r.name, "passed": r.passed, "metrics": r.metrics, "failures": r.failures}, indent=2))
        if not all(r.passed for r in results):
            sys.exit(1)
    elif cmd == "check-config":
        from app.core.config import Settings

        try:
            s = Settings()
        except Exception as exc:  # noqa: BLE001
            sys.exit(f"configuration invalid: {exc}")
        if s.is_production and not s.CLIENT_IP_HEADER:
            sys.exit("configuration invalid: Production requires CLIENT_IP_HEADER (Railway: X-Real-IP)")
        print(f"configuration valid for {s.APP_ENV}")
    else:
        sys.exit(f"unknown command {cmd!r}\n{__doc__}")


if __name__ == "__main__":
    main()
