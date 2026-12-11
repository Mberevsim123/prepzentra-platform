"""Research & publishing pipeline (docs/agents.md §9).

discover (sources / search) → fetch (SSRF-safe, robots) → extract → score credibility → detect fraud signals
→ de-duplicate → record finding → draft post → automatic publishing checks → human editorial review → publish
→ monitor (source changes, expiry, broken links).

Rules enforced here, not by the model: a finding needs a source URL; fraud signals and low credibility block
submission; nothing is published without a human holding `jobs.publish`; deadlines and links are only what the
agent recorded from a source (never invented by this code)."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.core.text import plain_text
from app.core.time import utcnow
from app.events.outbox import emit
from app.modules.agents.models import FindingStatus, PublishingReview, ResearchFinding, ResearchSource
from app.modules.audit import service as audit
from app.modules.identity.permissions import SUPER_ADMIN

log = get_logger(__name__)

OFFICIAL_SUFFIXES = (".gov.ng", ".gov", ".edu.ng", ".edu", ".ac.uk", ".mil.ng", ".int")
LOW_TRUST_HOSTS = ("blogspot.", "wordpress.com", "medium.com", "facebook.com", "fb.com", "whatsapp.com", "wa.me",
                   "t.me", "telegram.", "bit.ly", "tinyurl.", "linktr.ee", "google.com/forms", "forms.gle")
FRAUD_PATTERNS = [
    (re.compile(r"\b(application|registration|processing|form|screening)\s+fee\b", re.I), "asks for an application fee"),
    (re.compile(r"\bpay\s+(?:₦|n|ngn)?\s?\d", re.I), "asks for payment"),
    (re.compile(r"\b(guaranteed|100%)\s+(employment|job|admission|placement)\b", re.I), "guarantees selection"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@(gmail|yahoo|hotmail|outlook)\.com", re.I), "uses a personal e-mail address"),
    (re.compile(r"\b(apply|application|pay|payment|fee|send (?:your )?(?:cv|details|documents))\b.{0,40}\b(whatsapp|whats\s?app)\b"
                r"|\b(whatsapp|whats\s?app)\b.{0,30}\+?\d{7,}.{0,40}\b(apply|application|cv|pay|payment|fee)\b", re.I),
     "asks applicants to apply via WhatsApp"),
    (re.compile(r"\b(bit\.ly|tinyurl|cutt\.ly|shorturl)\b", re.I), "uses a link shortener"),
    (re.compile(r"\blimited\s+slots?\b.{0,40}\b(pay|fee)\b", re.I), "pressures applicants to pay"),
]


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def credibility(url: str, *, trusted_domains: set[str] | None = None) -> int:
    """0–100. Official government/education domains and known employer sites score highest."""
    host = _host(url)
    if not host:
        return 0
    if any(t in url.lower() for t in LOW_TRUST_HOSTS):
        return 15
    if host.endswith(OFFICIAL_SUFFIXES) or any(host == d or host.endswith("." + d) for d in (trusted_domains or set())):
        return 90
    if host.endswith((".org.ng", ".org", ".com.ng", ".ng")):
        return 60
    return 45


_NEGATION = re.compile(r"\b(no|not|never|free|without|zero)\b[^.!?]{0,30}$", re.I)


def fraud_signals(*texts: str) -> list[str]:
    """Recruitment-fraud signals. A match preceded by a negation in the same sentence ("there is no application
    fee", "never pay anyone") is not a signal."""
    blob = " ".join(t for t in texts if t)
    found = set()
    for rx, label in FRAUD_PATTERNS:
        for m in rx.finditer(blob):
            if not _NEGATION.search(blob[max(0, m.start() - 40):m.start()]):
                found.add(label)
                break
    return sorted(found)


def content_hash(url: str, title: str) -> str:
    norm = re.sub(r"\W+", " ", f"{url.split('?')[0].rstrip('/').lower()} {title.lower()}").strip()
    return hashlib.sha256(norm.encode()).hexdigest()


async def trusted_domains(db: AsyncSession) -> set[str]:
    """Domains of employers on record and of HIGH-credibility curated sources."""
    from app.modules.catalogue.models import Employer

    out = {_host(w) for w in (await db.scalars(select(Employer.website).where(Employer.website.is_not(None)))).all()}
    out |= {_host(u) for u in (await db.scalars(select(ResearchSource.url).where(ResearchSource.credibility == "HIGH"))).all()}
    return {h.removeprefix("www.") for h in out if h}


# ================================================================================================ findings
async def record_finding(db: AsyncSession, *, url: str, title: str, summary: str, category: str | None,
                         published_at: datetime | None, deadline_at: datetime | None, application_url: str | None,
                         task_id: uuid.UUID | None, source_id: uuid.UUID | None = None) -> tuple[ResearchFinding, bool]:
    """Store a finding; returns (finding, created). Duplicates (same normalised URL + title) are not stored twice."""
    title, summary = plain_text(title)[:300], plain_text(summary)[:4000]
    h = content_hash(url, title)
    existing = await db.scalar(select(ResearchFinding).where(ResearchFinding.content_hash == h))
    if existing:
        return existing, False
    trusted = await trusted_domains(db)
    score = credibility(url, trusted_domains=trusted)
    if application_url:
        score = min(score, max(credibility(application_url, trusted_domains=trusted), 30))
    f = ResearchFinding(source_id=source_id, url=url[:500], title=title, summary=summary, category=category,
                        published_at=published_at, deadline_at=deadline_at,
                        application_url=application_url[:500] if application_url else None, credibility_score=score,
                        fraud_signals=fraud_signals(title, summary, application_url or ""), content_hash=h,
                        found_by_task_id=task_id)
    if deadline_at and deadline_at < utcnow():
        f.status = FindingStatus.EXPIRED
    db.add(f)
    await db.flush()
    await emit(db, "research.opportunity.discovered", {"finding_id": f.id, "credibility": score,
                                                       "fraud_signals": f.fraud_signals})
    return f, True


def publishing_checks(f: ResearchFinding) -> dict[str, Any]:
    """Deterministic policy validation before any human sees the draft."""
    checks = {
        "has_source": bool(f.url),
        "source_is_https": f.url.startswith("https://"),
        "credible_source": f.credibility_score >= 60,
        "no_fraud_signals": not f.fraud_signals,
        "deadline_not_passed": f.deadline_at is None or f.deadline_at > utcnow(),
        "has_application_link": bool(f.application_url),
        "application_link_https": bool(f.application_url) and f.application_url.startswith("https://"),
    }
    checks["passed"] = all(checks.values())
    return checks


async def submit_for_review(db: AsyncSession, *, finding_id: uuid.UUID, actor_id: uuid.UUID, task_id: uuid.UUID | None,
                            agent_slug: str) -> PublishingReview:
    """Create a DRAFT job post from a finding and open an editorial review. Blocked if policy checks fail."""
    from app.modules.content import service as content

    f = await db.get(ResearchFinding, finding_id, with_for_update=True)
    if f is None:
        raise NotFound("Finding not found.")
    if f.status not in (FindingStatus.NEW, FindingStatus.VERIFIED):
        raise Conflict(f"This finding is already {f.status.lower()}.", code="FINDING_NOT_OPEN")
    checks = publishing_checks(f)
    if not checks["passed"]:
        failed = [k for k, v in checks.items() if k != "passed" and not v]
        raise ValidationFailed(f"Publishing checks failed: {', '.join(failed)}.", code="PUBLISHING_CHECKS_FAILED")
    description = (f"{f.summary}\n\nSource: {f.url}" + (f"\nPublished: {f.published_at:%d %B %Y}" if f.published_at else "")
                   + f"\nVerified by PrepZentra research on {utcnow():%d %B %Y}.")
    data: dict[str, Any] = {"title": f.title[:200], "summary": f.summary[:500], "description": description[:50_000],
                            "external_application_url": f.application_url,
                            "change_note": f"Drafted by agent ({agent_slug}) from research finding {f.id}"}
    if f.deadline_at:
        data["application_deadline"] = f.deadline_at
    job = await content.create_job(db, actor_id, data)
    review = PublishingReview(job_id=job.id, finding_id=f.id, requested_by_task_id=task_id, checks=checks)
    db.add(review)
    f.status, f.job_id = FindingStatus.DRAFTED, job.id
    await db.flush()
    await emit(db, "content.verification.completed", {"finding_id": f.id, "job_id": job.id, "review_id": review.id,
                                                      "passed": True})
    return review


async def decide_review(db: AsyncSession, principal: Any, review_id: uuid.UUID, approve: bool, note: str | None) -> PublishingReview:
    """Human editorial decision. Approving publishes the post through the normal content workflow."""
    from app.modules.content import service as content
    from app.modules.content.models import Job

    r = await db.get(PublishingReview, review_id, with_for_update=True)
    if r is None:
        raise NotFound("Review not found.")
    if r.status != "PENDING":
        raise Conflict("This review has already been decided.", code="ALREADY_DECIDED")
    job = await db.get(Job, r.job_id)
    if approve and job is not None and job.created_by == principal.user.id and SUPER_ADMIN not in principal.roles:
        raise Forbidden("Someone other than the requester must approve publication.", code="MAKER_CHECKER")
    r.status, r.reviewer_id, r.decided_at = ("APPROVED" if approve else "REJECTED"), principal.user.id, utcnow()
    r.note = plain_text(note)[:500] if note else None
    f = await db.get(ResearchFinding, r.finding_id) if r.finding_id else None
    if approve:
        await content.publish_job(db, principal.user.id, r.job_id)
        if f:
            f.status = FindingStatus.PUBLISHED
    elif f:
        f.status, f.verification_note = FindingStatus.REJECTED, r.note
    audit.record(db, action=f"agents.publishing_{r.status.lower()}", actor_id=principal.user.id,
                 resource_type="publishing_review", resource_id=r.id, details={"job_id": str(r.job_id)})
    await db.commit()
    return r


async def set_finding_status(db: AsyncSession, principal: Any, finding_id: uuid.UUID, status: str, note: str | None) -> ResearchFinding:
    f = await db.get(ResearchFinding, finding_id, with_for_update=True)
    if f is None:
        raise NotFound("Finding not found.")
    if status not in (FindingStatus.VERIFIED, FindingStatus.REJECTED):
        raise ValidationFailed("Findings can be marked verified or rejected.")
    f.status, f.verified_at = status, utcnow()
    f.verification_note = plain_text(note)[:500] if note else None
    audit.record(db, action=f"agents.finding_{status.lower()}", actor_id=principal.user.id,
                 resource_type="research_finding", resource_id=f.id)
    await db.commit()
    return f


# ================================================================================================ monitoring jobs
async def monitor_sources(db: AsyncSession, limit: int = 10) -> dict[str, int]:
    """Check due curated sources for changes (deterministic; no model). Changes raise `research.source.changed`,
    which EVENT schedules can subscribe to so the research agent reviews them."""
    from app.integrations.web.fetch import WebFetchError, get_fetcher

    now = utcnow()
    due = []
    for s in (await db.scalars(select(ResearchSource).where(ResearchSource.active.is_(True))
                               .order_by(ResearchSource.last_checked_at.asc().nullsfirst()).limit(limit * 3))).all():
        if s.last_checked_at is None or s.last_checked_at + timedelta(hours=s.check_interval_hours) <= now:
            due.append(s)
    changed = checked = 0
    for s in due[:limit]:
        checked += 1
        s.last_checked_at = now
        try:
            page = await get_fetcher().fetch(s.url)
        except WebFetchError as exc:
            s.last_status = str(exc)[:120]
            continue
        h = hashlib.sha256(page.text.encode()).hexdigest()
        s.last_status = f"HTTP {page.status}"
        if s.last_hash and s.last_hash != h:
            changed += 1
            await emit(db, "research.source.changed", {"source_id": s.id, "url": s.url, "name": s.name,
                                                       "category": s.category})
        s.last_hash = h
    await db.commit()
    return {"checked": checked, "changed": changed} if checked else {}


async def expire_findings(db: AsyncSession) -> int:
    """Open findings whose deadline passed are expired (and announced) so nothing stale gets drafted."""
    now = utcnow()
    rows = (await db.scalars(select(ResearchFinding).where(
        ResearchFinding.deadline_at < now,
        ResearchFinding.status.in_((FindingStatus.NEW, FindingStatus.VERIFIED, FindingStatus.DRAFTED)))
        .with_for_update(skip_locked=True))).all()
    for f in rows:
        f.status = FindingStatus.EXPIRED
        await emit(db, "content.expired", {"finding_id": f.id, "job_id": f.job_id})
    await db.commit()
    return len(rows)
