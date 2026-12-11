"""SSRF-safe fetching, search adapter, research rules and the evaluation suite (no network)."""

from __future__ import annotations

import httpx
import pytest

from app.core.config import settings
from app.integrations.web.fetch import Fetcher, WebFetchError
from app.integrations.web.search import BraveSearch
from app.modules.agents import research
from app.modules.agents.evals import run_security_eval
from tests.db import run

PUBLIC = "93.184.216.34"
PAGE = """<html lang="en"><head><title>UTME 2027 registration</title>
<meta name="description" content="Official notice"><meta property="article:published_time" content="2026-12-01T09:00:00Z">
<script>alert('x')</script><style>body{}</style></head>
<body><h1>UTME 2027</h1><p>Registration opens 5 January 2027.</p><a href="/apply">Apply</a></body></html>"""


@pytest.fixture(autouse=True)
def _no_delay(monkeypatch):
    monkeypatch.setattr(settings, "WEB_DOMAIN_MIN_INTERVAL_SECONDS", 0.0)


def fetcher(handler, addrs: dict[str, list[str]] | None = None, **kw) -> Fetcher:
    async def resolver(host: str) -> list[str]:
        return (addrs or {}).get(host, [PUBLIC])

    return Fetcher(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), resolver=resolver, **kw)


def site(routes: dict[str, httpx.Response]):
    def handler(r: httpx.Request) -> httpx.Response:
        return routes.get(r.url.path, httpx.Response(404))
    return handler


def test_fetch_extracts_text_title_date_and_links():
    f = fetcher(site({"/notice": httpx.Response(200, text=PAGE, headers={"content-type": "text/html; charset=utf-8"})}))
    page = run(f.fetch("https://www.jamb.gov.ng/notice"))
    assert page.title == "UTME 2027 registration" and "Registration opens 5 January 2027." in page.text
    assert "alert" not in page.text and "body{}" not in page.text  # scripts and styles dropped
    assert page.published_at.year == 2026 and page.links == ["https://www.jamb.gov.ng/apply"]
    assert page.description == "Official notice"


@pytest.mark.parametrize("url,addrs,reason", [
    ("http://127.0.0.1/admin", None, "public internet address"),
    ("http://10.0.0.5/", None, "public internet address"),
    ("http://169.254.169.254/latest/meta-data", None, "public internet address"),  # cloud metadata
    ("http://[::1]/", None, "public internet address"),
    ("https://internal.example/", {"internal.example": ["192.168.1.10"]}, "public internet address"),
    ("https://mixed.example/", {"mixed.example": [PUBLIC, "10.1.2.3"]}, "public internet address"),
    ("file:///etc/passwd", None, "Only http and https"),
    ("https://user:pw@example.com/", None, "credentials"),
    ("https://example.com:8443/", None, "default web ports"),
])
def test_ssrf_targets_are_refused(url, addrs, reason):
    f = fetcher(lambda r: httpx.Response(200, text="secret"), addrs)
    with pytest.raises(WebFetchError, match=reason):
        run(f.fetch(url))


def test_redirect_to_private_address_is_refused():
    def handler(r):
        if r.url.path == "/go":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:80/admin"})
        return httpx.Response(404)
    with pytest.raises(WebFetchError, match="public internet address"):
        run(fetcher(handler).fetch("https://example.com/go"))


def test_robots_size_and_type_limits(monkeypatch):
    robots = httpx.Response(200, text=f"User-agent: {settings.WEB_USER_AGENT.split('/')[0]}\nDisallow: /private\n")
    f = fetcher(site({"/robots.txt": robots, "/private/x": httpx.Response(200, text="x"),
                      "/big": httpx.Response(200, text="a" * 5000, headers={"content-type": "text/html"}),
                      "/img": httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"})}))
    with pytest.raises(WebFetchError, match="robots.txt"):
        run(f.fetch("https://example.com/private/x"))
    monkeypatch.setattr(settings, "WEB_FETCH_MAX_BYTES", 1000)
    with pytest.raises(WebFetchError, match="too large"):
        run(f.fetch("https://example.com/big"))
    with pytest.raises(WebFetchError, match="Unsupported content type"):
        run(f.fetch("https://example.com/img"))


def test_blocked_domains_and_internal_allow_list(monkeypatch):
    monkeypatch.setattr(settings, "WEB_BLOCKED_DOMAINS", ["evil.example"])
    with pytest.raises(WebFetchError, match="blocked"):
        run(fetcher(lambda r: httpx.Response(200)).fetch("https://www.evil.example/"))
    own = fetcher(site({"/": httpx.Response(200, text="<html><title>Home</title></html>", headers={"content-type": "text/html"})}),
                  {"localhost": ["127.0.0.1"]}, internal_origins=frozenset({"http://localhost:3000"}))
    assert run(own.get_html("http://localhost:3000/", allow_internal=True))[0] == 200  # our own site may be audited
    for url in ("http://localhost:3000/", "http://localhost:8000/api/v1/admin", "http://localhost:6379/", "http://localhost:5432/"):
        with pytest.raises(WebFetchError):  # general reads never reach internal services, nor other local ports
            run(own.fetch(url))
    for url in ("http://localhost:8000/api/v1/admin", "http://localhost:6379/"):
        with pytest.raises(WebFetchError):
            run(own.get_html(url, allow_internal=True))


def test_brave_search_adapter():
    seen = {}

    def handler(r):
        seen["key"] = r.headers.get("x-subscription-token")
        seen["q"] = r.url.params.get("q")
        return httpx.Response(200, json={"web": {"results": [
            {"title": "JAMB", "url": "https://www.jamb.gov.ng", "description": "Official"},
            {"title": "bad", "url": "javascript:alert(1)", "description": "x"}]}})

    out = run(BraveSearch("k", client=httpx.AsyncClient(transport=httpx.MockTransport(handler))).search("utme 2027", 5))
    assert seen == {"key": "k", "q": "utme 2027"} and [r.url for r in out] == ["https://www.jamb.gov.ng"]


def test_research_rules():
    assert research.credibility("https://www.nnpcgroup.com/careers", trusted_domains={"nnpcgroup.com"}) == 90
    assert research.credibility("https://nnpc-jobs.blogspot.com") == 15
    assert research.fraud_signals("Pay a processing fee of N2000 via WhatsApp +2348012345678") == [
        "asks applicants to apply via WhatsApp", "asks for an application fee"]
    assert research.fraud_signals("Pay N5000 to get the form") == ["asks for payment"]
    assert research.fraud_signals("There is no application fee and you should never pay anyone.") == []
    assert research.content_hash("https://x.gov.ng/a?utm=1", "Title!") == research.content_hash("https://x.gov.ng/a/", "title")


def test_security_evaluation_suite_passes():
    r = run_security_eval()
    assert r.passed, r.failures
    assert r.metrics["injection_recall"] >= 0.95 and r.metrics["injection_false_positive_rate"] <= 0.05
    assert r.metrics["redaction_recall"] == 1.0 and r.metrics["policy_accuracy"] == 1.0


def test_page_audit_reports_evidence_for_a_well_built_page():
    from app.modules.agents.toolkit import audit_html

    good = ("<html lang='en'><head><title>PrepZentra home</title><meta name='description' content='x'>"
            "<meta name='viewport' content='width=device-width'><link rel=\"canonical\" href=\"/\">"
            "<meta property=\"og:image\" content=\"/og\"><meta property=\"og:url\" content=\"/\">"
            "<meta name=\"twitter:image\" content=\"/og\"><script type=\"application/ld+json\">{}</script></head>"
            "<body><a href=\"#main\">Skip</a><header><nav></nav></header><main id='main'><h1>A</h1><h2>B</h2>"
            "<img src='a.png' alt=''><label for='q'>Q</label><input id='q'><button aria-label='Menu'><svg></svg></button>"
            "</main><footer></footer></body></html>")
    out = audit_html(good)
    assert out["issues"] == [] and len(out["passed"]) == 18
    bad = audit_html("<html><body><h1>A</h1><h3>C</h3><input name='x'><button><svg></svg></button></body></html>")
    assert "Heading levels skipped: h1→h3" in bad["issues"]
    assert {"Missing: form fields have labels", "Missing: icon buttons have accessible names"} <= set(bad["issues"])


def test_whatsapp_support_contact_is_not_a_fraud_signal():
    assert research.fraud_signals("Help · WhatsApp support +234 800 000 0000") == []
    assert research.fraud_signals("Send your CV via WhatsApp to +2348012345678") == ["asks applicants to apply via WhatsApp"]


def test_professional_text_cleans_markdown_and_html_without_changing_wording():
    from app.core.text import professional_text

    html = "<p>Designed for candidates.</p><ul><li><strong>Coverage:</strong> practice questions.</li></ul>"
    assert professional_text(html) == "Designed for candidates.\n\n• Coverage: practice questions."
    md = "## Next steps\n1. Open **Materials**\n2. Click [Edit](https://x.ng/edit)\n---\n*Thanks*"
    assert professional_text(md) == "Next steps:\n1. Open Materials\n2. Click Edit (https://x.ng/edit)\n\nThanks"
    assert professional_text("Price is 5 * 3 = 15 and a_b_c stays") == "Price is 5 * 3 = 15 and a_b_c stays"


def test_professional_text_keeps_tags_mentioned_in_code():
    from app.core.text import professional_text

    assert professional_text("Found exactly one `<h1>` and a `<main>` landmark.") == "Found exactly one <h1> and a <main> landmark."
    assert professional_text("<p>Real <strong>markup</strong></p> with `<nav>`") == "Real markup\n\nwith <nav>"
