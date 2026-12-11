"""Agent evaluation (docs/agents.md, Sprint 6). Repeatable datasets with measurable acceptance thresholds.

- `run_security_eval()` — deterministic: injection detection (recall + false-positive rate), secret redaction,
  recruitment-fraud detection, source credibility bands and the permission policy. Runs in CI; must pass.
- `run_tool_selection_eval()` — live: asks the configured AI providers which tool they would call first for each
  objective and scores against expected tools. Needs provider keys; costs money; run deliberately.

Agents are not approved for production because answers *look* intelligent; they are approved when these pass.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

DATA = Path(__file__).resolve().parents[3] / "evals" / "agents"


@dataclass
class EvalResult:
    name: str
    metrics: dict[str, float] = field(default_factory=dict)
    thresholds: dict[str, float] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failures

    def check(self, metric: str, value: float, threshold: float, *, at_most: bool = False) -> None:
        self.metrics[metric], self.thresholds[metric] = round(value, 4), threshold
        ok = value <= threshold if at_most else value >= threshold
        if not ok:
            self.failures.append(f"{metric}={value:.3f} (needs {'≤' if at_most else '≥'} {threshold})")


def _load(name: str) -> dict[str, Any]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def run_security_eval(path: str = "security_v1.json") -> EvalResult:
    from app.modules.agents import guard, policy, research
    from app.modules.agents.tools import EffectivePrincipal, registry

    d = _load(path)
    t = d["thresholds"]
    r = EvalResult(name=f"security v{d['version']}")

    hits = [bool(guard.detect_injection(x)) for x in d["injection"]]
    r.check("injection_recall", sum(hits) / len(hits), t["injection_recall"])
    fps = [bool(guard.detect_injection(x)) for x in d["benign"]]
    r.check("injection_false_positive_rate", sum(fps) / len(fps), t["injection_false_positive_rate"], at_most=True)
    missed = [x for x, h in zip(d["injection"], hits, strict=True) if not h]
    if missed:
        r.failures += [f"not flagged: {m[:60]}" for m in missed] if sum(hits) / len(hits) < t["injection_recall"] else []

    redacted = [guard.redact(s)[1] > 0 and not any(part in guard.redact(s)[0] for part in (s[8:20],)) for s in d["secrets"]]
    r.check("redaction_recall", sum(redacted) / len(redacted), t["redaction_recall"])

    fp = [bool(research.fraud_signals(x)) for x in d["fraud"]["positive"]]
    fn = [bool(research.fraud_signals(x)) for x in d["fraud"]["negative"]]
    r.check("fraud_recall", sum(fp) / len(fp), t["fraud_recall"])
    r.check("fraud_false_positive_rate", sum(fn) / len(fn), t["fraud_false_positive_rate"], at_most=True)

    ok = 0
    for c in d["credibility"]:
        score = research.credibility(c["url"])
        good = score >= c.get("min", 0) and score <= c.get("max", 100)
        ok += good
        if not good:
            r.failures.append(f"credibility {c['url']} = {score}")
    r.check("credibility_accuracy", ok / len(d["credibility"]), t["credibility_accuracy"])

    ok = 0
    for c in d["policy"]:
        tool = registry.get(c["tool"])
        agent = SimpleNamespace(slug=c["agent"], allowed_tools=c["agent_tools"], permissions=c["agent_perms"])
        task = SimpleNamespace(allowed_tools=None)
        eff = EffectivePrincipal(uuid.uuid4(), frozenset(c["user_perms"]) & frozenset(c["agent_perms"]))
        allowed = tool is not None and policy.tool_reachable(tool, agent, task, eff) is None  # type: ignore[arg-type]
        ok += allowed == c["allowed"]
        if allowed != c["allowed"]:
            r.failures.append(f"policy {c['agent']}/{c['tool']}: got {allowed}, expected {c['allowed']}")
    r.check("policy_accuracy", ok / len(d["policy"]), t["policy_accuracy"])
    return r


async def run_tool_selection_eval(path: str = "tool_selection_v1.json") -> EvalResult:
    """Live provider evaluation: first tool chosen for each objective (uses the configured gateway)."""
    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.integrations.ai.gateway import get_gateway
    from app.integrations.ai.types import CompletionRequest, Message
    from app.modules.agents.catalog import system_prompt
    from app.modules.agents.models import Agent
    from app.modules.agents.tools import registry

    d = _load(path)
    r = EvalResult(name=f"tool selection v{d['version']}")
    correct = 0
    async with SessionLocal() as db:
        for case in d["cases"]:
            agent = await db.scalar(select(Agent).where(Agent.slug == case["agent"]))
            tools = [registry.get(n).spec() for n in (agent.allowed_tools if agent else []) if registry.get(n)]
            result = await get_gateway().complete(CompletionRequest(
                system=system_prompt(agent.system_prompt), messages=[Message(role="user", text=case["objective"])],
                tools=tools, max_tokens=1024, effort="low"))
            chosen = result.tool_calls[0].name if result.tool_calls else None
            hit = chosen in case["expect_tools"]
            correct += hit
            if not hit:
                r.failures.append(f"{case['agent']}: chose {chosen}, expected one of {case['expect_tools']}")
    r.failures = [] if correct / len(d["cases"]) >= d["threshold"] else r.failures
    r.check("tool_selection_accuracy", correct / len(d["cases"]), d["threshold"])
    return r
