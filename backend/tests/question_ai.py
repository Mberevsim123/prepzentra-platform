"""Two simulated AI providers for question generation: one writes, the other checks."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select, text

from app.integrations.ai.gateway import Gateway, set_gateway
from app.integrations.ai.memory_provider import reply
from app.integrations.ai.types import AITransientError, Completion, CompletionRequest
from app.modules.academic.exam_setup import seed_examinations
from app.modules.academic.models import Examination, Subject
from app.modules.question_generation import pipeline, prompts
from tests.db import SessionLocal, run, sync_engine

GEN = "/admin/question-generation"
SYLLABUS = (
    "MATHEMATICS SYLLABUS. 1. Number bases: operations in different number bases from 2 to 10; conversion from one base "
    "to another. 2. Fractions, decimals and percentages: significant figures, simple interest, profit and loss. "
    "3. Indices, logarithms and surds: laws of indices, standard form."
)
TOPICS = [
    {"name": "Number bases", "outline": "Convert whole numbers between bases and calculate in bases up to ten.",
     "quote": "Number bases: operations in different", "subtopics": ["Conversion", "Quantum bases"]},
    {"name": "Fractions, decimals and percentages", "outline": "Work with fractions, rounding, interest, profit and loss.",
     "quote": "significant figures, simple interest", "subtopics": ["Simple interest"]},
    {"name": "Matrices", "outline": "Add and multiply two by two matrices correctly.",
     "quote": "Matrices and determinants of order two", "subtopics": []},  # not in the syllabus
]


def block(req: CompletionRequest, tag: str) -> Any:
    return json.loads(re.search(rf"<{tag}>\n(.*?)\n</{tag}>", req.messages[0].text, re.S).group(1))


class FakeAI:
    """Behaves correctly unless a test changes `questions`, `answers`, `reviews` or `down`."""

    model = "fake-1"

    def __init__(self, name: str) -> None:
        self.name = name
        self.down = False
        self.serial = 0
        self.requests: list[tuple[str, CompletionRequest]] = []
        self.make = self.sum_question
        self.edit_answer = lambda a: a
        self.edit_review = lambda r: r
        self.topics = TOPICS
        self.cost_tokens = (1000, 1000)

    @staticmethod
    def sum_question(n: int) -> dict:
        a = 100 + n
        return {"passage": None, "stem": f"What is {a} + 7 in base ten?", "correct_answer": str(a + 7),
                "wrong_answers": [str(a + 6), str(a + 8), str(a - 7)], "difficulty": "EASY", "subtopic": "Conversion",
                "explanation": f"Add the units first: {a} and 7 make {a + 7}. Taking 7 away is the usual mistake."}

    def step(self, req: CompletionRequest) -> str:
        return next(k for k in ("RESEARCH", "GENERATE", "ANSWER", "REVIEW") if getattr(prompts, k) in req.system)

    def seen(self, step: str) -> list[CompletionRequest]:
        return [r for s, r in self.requests if s == step]

    async def complete(self, req: CompletionRequest, sink: Any = None) -> Completion:
        step = self.step(req)
        if self.down:
            raise AITransientError(f"{self.name}: down")
        self.requests.append((step, req))
        return reply(json.dumps(getattr(self, step.lower())(req)), provider=self.name, model=self.model,
                     tokens=self.cost_tokens)

    def research(self, req: CompletionRequest) -> dict:
        return {"topics": self.topics}

    def generate(self, req: CompletionRequest) -> dict:
        out = []
        for _ in range(block(req, "task")["questions_wanted"]):
            self.serial += 1
            out.append(self.make(self.serial))
        return {"questions": out}

    def answer(self, req: CompletionRequest) -> dict:
        found = []
        for q in block(req, "questions"):
            m = re.search(r"What is (\d+) \+ 7", q["question"])
            right = str(int(m.group(1)) + 7) if m else None
            letter = next((k for k, v in q["options"].items() if v == right), None)
            found.append(self.edit_answer({"id": q["id"], "choice": letter, "one_correct": True, "sure": True}))
        return {"answers": [a for a in found if a]}

    def review(self, req: CompletionRequest) -> dict:
        ok = {"answer_correct": True, "explanation_correct": True, "on_topic": True, "clear": True, "exam_standard": True,
              "repeated": False, "note": ""}
        return {"reviews": [r for q in block(req, "questions") if (r := self.edit_review({"id": q["id"], **ok}))]}


def install() -> tuple[FakeAI, FakeAI]:
    writer, checker = FakeAI("writer"), FakeAI("checker")
    set_gateway(Gateway([writer, checker]))
    return writer, checker


def seed_maths() -> dict[str, str]:
    with sync_engine.begin() as conn:
        seed_examinations(conn)
    with SessionLocal() as db:
        return {"examination_id": str(db.scalar(select(Examination.id).where(Examination.code == "UTME"))),
                "subject_id": str(db.scalar(select(Subject.id).where(Subject.code == "MATHEMATICS")))}


def switch(owner, ids: dict[str, str], *, on: bool = True, session: int = 5, target: int = 10, expect: int = 200):
    r = owner.put(f"{GEN}/subjects/{ids['examination_id']}/{ids['subject_id']}",
                  {"session_size": session, "bank_target": target, "auto_generate": on})
    assert r.status_code == expect, r.text
    return r


def add_syllabus(owner, ids: dict[str, str], body: str = SYLLABUS):
    r = owner.post(f"{GEN}/references", {**ids, "title": "UTME Mathematics syllabus",
                                         "url": "https://example.org/maths", "text": body})
    assert r.status_code == 201, r.text
    return r.json()


def tick() -> int:
    return run(pipeline.run_jobs())


def sql(statement: str, **params: Any) -> list[Any]:
    with sync_engine.begin() as conn:
        result = conn.execute(text(statement), params)
        return list(result.all()) if result.returns_rows else []


def due_now() -> None:
    sql("UPDATE question_jobs SET not_before = NULL WHERE status = 'QUEUED'")
