"""Live (streamed) agent answers: what the worker publishes, what the SSE endpoints relay and to whom, and how a
provider fallback mid-answer is handled."""

from __future__ import annotations

import json

from app.integrations.ai.gateway import Gateway
from app.integrations.ai.memory_provider import MemoryProvider, reply
from app.integrations.ai.types import AITransientError, CompletionRequest, Message
from app.modules.agents import live
from tests.agents_support import run_agents, start
from tests.db import run
from tests.helpers import make_customer, make_staff


def events(task_id: str) -> list[dict]:
    return [e for _, e in run(live.read(task_id, "0", 0))]


def sse(body: str) -> list[tuple[str, dict]]:
    out = []
    for chunk in body.split("\n\n"):
        kind = next((line[7:] for line in chunk.splitlines() if line.startswith("event: ")), None)
        data = next((line[6:] for line in chunk.splitlines() if line.startswith("data: ")), None)
        if kind and data is not None:
            out.append((kind, json.loads(data)))
    return out


def test_assistant_answer_streams_clean_redacted_snapshots(client, ai):
    customer = make_customer(client)
    ai.script += [reply("Let me check your orders first.", tools=[("my.orders", {})]),
                  reply("You have **no orders** yet.\n\n## Next step\n* Write to someone@else.example for help.")]
    tid = customer.post("/assistant/ask", {"question": "Where is my order?"}).json()["id"]
    run_agents()

    evs = events(tid)
    kinds = [e["type"] for e in evs]
    assert evs[0] == {"type": "status", "text": "Thinking…"}
    assert {"type": "status", "text": "Checking your orders…"} in evs
    assert kinds.index("reset") < kinds.index("status", 1)  # the preamble is withdrawn before the tool runs
    assert evs[-1] == {"type": "done", "status": "COMPLETED", "code": None}
    texts = [e["text"] for e in evs if e["type"] == "text"]
    assert len(texts) >= 2  # streamed in pieces, not one block
    assert all("**" not in t and "##" not in t and "someone@else.example" not in t for t in texts)
    final = customer.get(f"/assistant/answers/{tid}").json()["result"]
    assert texts[-1] == final  # the last snapshot is exactly the saved answer

    r = customer.get(f"/assistant/answers/{tid}/stream")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    relayed = sse(r.text)
    assert relayed[-1] == ("done", {"status": "COMPLETED", "code": None})
    assert ("text", {"text": final}) in relayed


def test_stream_endpoints_enforce_visibility(client, ai):
    customer, other = make_customer(client), make_customer(client)
    tid = customer.post("/assistant/ask", {"question": "Where is my order?"}).json()["id"]
    assert other.get(f"/assistant/answers/{tid}/stream").status_code == 404
    assert customer.get(f"/admin/agents/tasks/{tid}/stream").status_code == 403

    staff = make_staff(client, ["super_admin"])
    staff_task = start(staff, "operations")
    run_agents()
    r = staff.get(f"/admin/agents/tasks/{staff_task}/stream")
    assert r.status_code == 200 and sse(r.text)[-1][0] == "done"
    assert customer.get(f"/assistant/answers/{staff_task}/stream").status_code == 404


def test_finished_task_without_live_events_still_reports_done(client, ai):
    customer = make_customer(client)
    tid = customer.post("/assistant/ask", {"question": "Where is my order?"}).json()["id"]
    run_agents()
    run(live.get_redis().delete(live.key(tid)))  # events expired
    relayed = sse(customer.get(f"/assistant/answers/{tid}/stream").text)
    assert relayed == [("done", {"status": "COMPLETED"})]


class Recorder:
    def __init__(self) -> None:
        self.log: list[tuple[str, str]] = []

    async def delta(self, text: str) -> None:
        self.log.append(("delta", text))

    async def reset(self) -> None:
        self.log.append(("reset", ""))


class HalfThenFail:
    name, model = "flaky", "flaky-1"

    async def complete(self, req, sink=None):
        if sink is not None:
            await sink.delta("Partial answer that will be ")
        raise AITransientError("connection dropped mid-stream")


def test_gateway_resets_the_stream_before_falling_back():
    gw = Gateway([HalfThenFail(), MemoryProvider([reply("Complete answer from the backup provider.")])])
    sink = Recorder()
    req = CompletionRequest(system="s", messages=[Message(role="user", text="hi")], tools=[], max_tokens=100)
    result = run(gw.complete(req, sink=sink))
    assert result.text == "Complete answer from the backup provider."
    assert sink.log[0] == ("delta", "Partial answer that will be ")
    assert sink.log[1] == ("reset", "")
    assert "".join(t for k, t in sink.log[2:] if k == "delta") == result.text


def test_task_stream_throttles_and_flushes_everything(monkeypatch):
    published: list[tuple[str, dict]] = []

    async def fake_publish(task_id, type_, **data):
        published.append((type_, data))

    monkeypatch.setattr(live, "publish", fake_publish)
    s = live.TaskStream("t", frozenset({"me@example.com"}))

    async def go():
        for word in ("Contact ", "me@example.com ", "or ", "them@else.example ", "today.") * 10:
            await s.delta(word)
        await s.flush()

    run(go())
    texts = [d["text"] for k, d in published if k == "text"]
    assert 1 < len(texts) < 50  # far fewer messages than the 50 deltas
    assert texts[-1].endswith("today.") and "me@example.com" in texts[-1] and "them@else.example" not in texts[-1]
