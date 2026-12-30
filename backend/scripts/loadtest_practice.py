"""Load test for examination practice.

    python scripts/loadtest_practice.py fill                      # invented data, in a LOCAL database named "load"
    python scripts/loadtest_practice.py run --users 200 --think 2 # against a running API that uses that database

`fill` refuses any other database. It switches off triggers while inserting, so the database user must be a superuser.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.config import settings  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402

CANDIDATES, SESSIONS_EACH, QUESTIONS_PER_SUBJECT, TOPICS = 3000, 10, 240, 20

FILL = f"""
SET session_replication_role = replica;
SET statement_timeout = 0;
INSERT INTO users (id, email, password_hash, status, verified_at, failed_login_count, created_at, updated_at)
  SELECT gen_random_uuid(), 'load-' || n || '@example.com', '!', 'ACTIVE', now(), 0, now(), now()
  FROM generate_series(1, {CANDIDATES}) n;
INSERT INTO user_roles (user_id, role_id, assigned_at)
  SELECT u.id, r.id, now() FROM users u, roles r WHERE r.name = 'customer' AND u.email LIKE 'load-%';
CREATE TEMP TABLE staff AS SELECT id FROM users ORDER BY email LIMIT 1;
INSERT INTO exam_subscription_plans (id, name, price_kobo, duration_days, currency, status, scope_kind, created_by, reviewed_by,
    reviewed_at, owner_approved, created_at, updated_at)
  SELECT gen_random_uuid(), 'Load', 100000, 365, 'NGN', 'APPROVED', 'ALL', id, id, now(), true, now(), now() FROM staff;
INSERT INTO exam_subscriptions (id, user_id, plan_id, order_id, payment_id, status, starts_at, ends_at, created_at)
  SELECT gen_random_uuid(), u.id, p.id, gen_random_uuid(), gen_random_uuid(), 'ACTIVE', now() - interval '1 day',
         now() + interval '300 days', now() FROM users u, exam_subscription_plans p;
INSERT INTO question_sources (id, title, rights_holder, licence, status, created_by, reviewed_by, reviewed_at, owner_approved,
    created_at, updated_at)
  SELECT gen_random_uuid(), 'Load', 'Load', 'PREPZENTRA-ORIGINAL', 'APPROVED', id, id, now(), true, now(), now() FROM staff;
INSERT INTO academic_topics (id, subject_id, code, name, status, created_at, updated_at)
  SELECT gen_random_uuid(), s.id, 'T' || n, 'Topic ' || n, 'ACTIVE', now(), now()
  FROM academic_subjects s, generate_series(1, {TOPICS}) n;
CREATE TEMP TABLE q AS
  SELECT gen_random_uuid() AS id, gen_random_uuid() AS vid, gen_random_uuid() AS cid, es.examination_id, es.subject_id, n - 1 AS ord,
         (SELECT t.id FROM academic_topics t WHERE t.subject_id = es.subject_id AND t.code = 'T' || (n % {TOPICS} + 1)) AS topic_id
  FROM academic_examination_subjects es, generate_series(1, {QUESTIONS_PER_SUBJECT}) n;
INSERT INTO question_versions (id, question_id, number, stem, option_a, option_b, option_c, option_d, correct_option, explanation,
    difficulty, fingerprint, created_by, created_at)
  SELECT vid, q.id, 1, 'Load question ' || ord || repeat(' with some ordinary wording', 6), 'first', 'second', 'third', 'fourth', 'B',
         repeat('An explanation of ordinary length. ', 12), (ARRAY['EASY','MEDIUM','HARD'])[ord % 3 + 1], md5(q.id::text), staff.id, now()
  FROM q, staff;
INSERT INTO question_validations (id, version_id, method, validator_id, chosen_option, single_answer, explanation_correct, passed,
    owner_validated, created_at) SELECT cid, vid, 'HUMAN', staff.id, 'B', true, true, true, true, now() FROM q, staff;
INSERT INTO questions (id, examination_id, subject_id, topic_id, origin, created_with, source_id, status, published_version_id,
    published_validation_id, published_passed, published_fingerprint, created_by, created_at, updated_at)
  SELECT q.id, q.examination_id, q.subject_id, q.topic_id, 'PRACTICE', 'HUMAN', s.id, 'PUBLISHED', vid, cid, true, md5(q.id::text),
         staff.id, now(), now() FROM q, staff, question_sources s;
-- Everybody practises JAMB Mathematics, the hardest case: one busy subject and long histories in it.
CREATE TEMP TABLE hot AS SELECT q.* FROM q JOIN academic_subjects s ON s.id = q.subject_id AND s.code = 'MATHEMATICS'
  JOIN academic_examinations e ON e.id = q.examination_id AND e.code = 'UTME';
CREATE TEMP TABLE ps AS SELECT gen_random_uuid() AS id, u.id AS user_id, n FROM users u, generate_series(1, {SESSIONS_EACH}) n;
ANALYZE ps;
ANALYZE hot;
INSERT INTO practice_sessions (id, user_id, examination_id, subject_id, mode, status, total, finished_at, score, answered,
    marked_out_of, created_at, updated_at)
  SELECT ps.id, ps.user_id, h.examination_id, h.subject_id, 'LEARNING', 'COMPLETED', 40, now(), 20, 40, 40,
         now() - (n + 1) * interval '1 day', now() FROM ps, (SELECT DISTINCT examination_id, subject_id FROM hot) h;
INSERT INTO practice_items (session_id, position, question_id, version_id, option_order, chosen_option, is_correct, answered_at)
  SELECT ps.id, p, h.id, h.vid, 'ABCD', CASE WHEN p % 2 = 0 THEN 'B' ELSE 'A' END, p % 2 = 0, now() - n * interval '1 day'
  FROM ps, generate_series(1, 40) p, hot h WHERE h.ord = (ps.n * 40 + p) % {QUESTIONS_PER_SUBJECT};
SET session_replication_role = origin;
"""  # noqa: S608 - constants only


def _guard() -> None:
    url = urlsplit(settings.DATABASE_URL)
    if url.hostname not in ("127.0.0.1", "localhost") or url.path != "/load":
        sys.exit("Refused: this needs a local database named 'load'.")


async def fill() -> None:
    _guard()
    async with engine.begin() as conn:
        if await conn.scalar(text("SELECT count(*) FROM users")):
            sys.exit("Refused: the database already has users.")
        for statement in FILL.split(";\n"):
            if statement.strip():
                await conn.execute(text(statement))
    async with engine.connect() as conn:
        await (await conn.execution_options(isolation_level="AUTOCOMMIT")).execute(text("ANALYZE"))
        for table in ("users", "questions", "practice_sessions", "practice_items"):
            print(table, await conn.scalar(text(f"SELECT count(*) FROM {table}")))  # noqa: S608 - fixed names


async def tokens(count: int) -> list[str]:
    _guard()
    from app.modules.identity.models import User
    from app.modules.identity.service import create_session

    async with SessionLocal() as db:
        users = (await db.scalars(select(User).where(User.email.like("load-%")).order_by(text("random()")).limit(count))).all()
        found = [(await create_session(db, u, ip=None, user_agent="loadtest")).token for u in users]
        await db.commit()
    return found


async def run(base: str, count: int, think: float, seconds: float, ramp: float) -> None:
    times: dict[str, list[float]] = defaultdict(list)
    codes: Counter[tuple[str, int]] = Counter()
    keys = await tokens(count)
    steady = time.monotonic() + ramp  # arrivals are spread over the ramp; only what follows is measured
    stop = steady + seconds

    async def call(http: httpx.AsyncClient, token: str, name: str, method: str, path: str, body: dict | None = None):
        began = time.perf_counter()
        measured = time.monotonic() >= steady
        try:
            r = await http.request(method, base + path, json=body, headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError:
            codes[name, 0] += 1
            return None
        if measured:
            times[name].append(time.perf_counter() - began)
        codes[name, r.status_code] += 1
        return r.json() if r.status_code < 300 else None

    async def candidate(http: httpx.AsyncClient, token: str) -> None:
        await asyncio.sleep(random.uniform(0, max(ramp, 1)))  # noqa: S311
        exams = await call(http, token, "list exams", "GET", "/practice/examinations")
        if not exams:
            return
        jamb = next(e for e in exams if e["body"] == "JAMB")
        maths = next(s for s in jamb["subjects"] if s["name"] == "Mathematics")
        chosen = {"examination_id": jamb["examination_id"], "subject_id": maths["subject_id"]}
        while time.monotonic() < stop:
            open_now = await call(http, token, "history", "GET", "/practice/sessions?status=ACTIVE")
            if open_now and open_now["items"]:
                s = open_now["items"][0]
            else:
                s = await call(http, token, "start session", "POST", "/practice/sessions", chosen)
            if not s:
                return
            for n in range(1, s["total"] + 1):
                if time.monotonic() >= stop:
                    return
                q = await call(http, token, "read question", "GET", f"/practice/sessions/{s['id']}/questions/{n}")
                await asyncio.sleep(think * random.uniform(0.5, 1.5))  # noqa: S311
                if q and q["chosen_option"]:
                    continue  # answered before this session was resumed
                await call(http, token, "answer", "PUT", f"/practice/sessions/{s['id']}/questions/{n}/answer",
                           {"option": random.choice("ABCD")})  # noqa: S311
                if n % 10 == 0:
                    await call(http, token, "progress", "GET", f"/practice/progress/{jamb['examination_id']}")

    limits = httpx.Limits(max_connections=count, max_keepalive_connections=count)
    async with httpx.AsyncClient(timeout=30, limits=limits) as http:
        await asyncio.gather(*(candidate(http, t) for t in keys))
        took = time.monotonic() - steady
    total = sum(len(v) for v in times.values())
    print(json.dumps({"candidates": count, "seconds": round(took), "requests": total, "per_second": round(total / took)}))
    for name, v in sorted(times.items()):
        ms = sorted(x * 1000 for x in v)
        p95 = statistics.quantiles(ms, n=20)[18] if len(ms) > 1 else ms[0]
        print(f"{name:14} n={len(ms):6} median={statistics.median(ms):7.0f}ms p95={p95:7.0f}ms max={ms[-1]:7.0f}ms")
    print("not successful:", {f"{k[0]} {k[1]}": v for k, v in codes.items() if not 200 <= k[1] < 300} or "none")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["fill", "run"])
    parser.add_argument("--base", default="http://127.0.0.1:58000/api/v1")
    parser.add_argument("--users", type=int, default=200)
    parser.add_argument("--think", type=float, default=2.0)
    parser.add_argument("--seconds", type=float, default=40)
    parser.add_argument("--ramp", type=float, default=15)
    args = parser.parse_args()
    asyncio.run(fill() if args.what == "fill" else run(args.base, args.users, args.think, args.seconds, args.ramp))
