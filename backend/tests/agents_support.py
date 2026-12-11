"""Shared helpers for the agent integration tests (the `ai` fixture itself lives in tests/integration/conftest.py)."""

from __future__ import annotations

from sqlalchemy import text

from app.modules.agents import orchestrator
from app.modules.agents.catalog import AGENTS
from tests.db import SessionLocal, run


def reset_agents() -> None:
    """Built-in catalogue exactly as shipped (truncating users cascades into agent permission rows)."""
    from app.modules.agents.service import seed_agents
    from tests.db import sync_engine

    with sync_engine.begin() as conn:
        conn.execute(text("DELETE FROM agents WHERE is_builtin = false"))
        seed_agents(conn)
        for a in AGENTS:
            conn.execute(text("UPDATE agents SET status = :s, max_steps = NULL, daily_budget_usd = NULL WHERE slug = :slug"),
                         {"s": a["status"], "slug": a["slug"]})
        conn.execute(text("UPDATE agent_controls SET enabled = true, reason = NULL"))


def set_tools(slug: str, tools: list[str]) -> None:
    with SessionLocal() as db:
        aid = db.execute(text("SELECT id FROM agents WHERE slug = :s"), {"s": slug}).scalar()
        db.execute(text("DELETE FROM agent_capabilities WHERE agent_id = :a"), {"a": aid})
        for t in tools:
            db.execute(text("INSERT INTO agent_capabilities (agent_id, tool, enabled, created_at) VALUES (:a, :t, true, now())"),
                       {"a": aid, "t": t})
        db.commit()


def run_agents() -> int:
    return run(orchestrator.run_due())


def task(staff, task_id) -> dict:
    r = staff.get(f"/admin/agents/tasks/{task_id}")
    assert r.status_code == 200, r.text
    return r.json()


def start(staff, agent: str, objective: str = "Give me a status report for today.", **extra) -> str:
    r = staff.post("/admin/agents/tasks", {"agent": agent, "objective": objective, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def set_status(owner, slug: str, status: str = "ACTIVE") -> None:
    r = owner.patch(f"/admin/agents/registry/{slug}", {"status": status})
    assert r.status_code == 200, r.text
