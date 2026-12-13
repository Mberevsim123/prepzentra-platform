from __future__ import annotations

from datetime import timedelta

from app.core.time import utcnow
from app.modules.catalogue.models import ProductFile
from app.modules.content import service as content_service
from tests.db import SessionLocal, run_db
from tests.factories import make_pdf, publish_product, upload
from tests.helpers import API, make_customer, make_staff


def _team(client):
    return make_staff(client, ["editor"]), make_staff(client, ["publisher"])


def test_taxonomy_crud_and_public_listing(client):
    pub = make_staff(client, ["publisher"])
    parent = pub.post("/admin/categories", {"name": "Secondary School Exams"}).json()
    child = pub.post("/admin/categories", {"name": "WAEC", "parent_id": parent["id"]}).json()
    assert child["slug"] == "waec"
    r = pub.patch(f"/admin/categories/{parent['id']}", {"parent_id": child["id"]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "CATEGORY_CYCLE"
    assert pub.post("/admin/institutions", {"name": "University of Lagos", "short_name": "UNILAG"}).status_code == 201
    r = pub.post("/admin/employers", {"name": "Central Bank of Nigeria", "website": "http://cbn.gov.ng"})
    assert r.status_code == 422  # https only
    assert pub.post("/admin/employers", {"name": "Central Bank of Nigeria", "website": "https://cbn.gov.ng"}).status_code == 201
    names = [c["name"] for c in client.get(API + "/categories").json()]
    assert {"Secondary School Exams", "WAEC"} <= set(names)
    assert client.get(API + "/institutions").json()[0]["short_name"] == "UNILAG"


def test_editor_cannot_publish_and_customer_cannot_manage(client):
    editor, _ = _team(client)
    cust = make_customer(client)
    p = editor.post("/admin/products", {"title": "JAMB Physics", "price_kobo": 150000}).json()
    assert editor.post(f"/admin/products/{p['id']}/publish").status_code == 403
    assert cust.post("/admin/products", {"title": "Hack", "price_kobo": 1}).status_code == 403
    assert client.post(API + "/admin/products", json={"title": "Anon", "price_kobo": 1}).status_code == 401


def test_publication_requires_rights_but_not_a_file(client):
    editor, pub = _team(client)
    p = editor.post("/admin/products", {"title": "NECO Chemistry", "price_kobo": 200000}).json()
    r = pub.post(f"/admin/products/{p['id']}/publish")
    assert r.status_code == 409 and r.json()["error"]["code"] == "PUBLICATION_BLOCKED"
    assert r.json()["error"]["details"] == ["Approved distribution rights are required."]
    up = upload(editor, p["id"])
    assert up.status_code == 202 and up.json()["status"] == "QUARANTINED" and up.json()["scan_status"] == "PENDING"
    r = pub.post(f"/admin/files/{up.json()['id']}/publish")
    assert r.status_code == 409 and r.json()["error"]["code"] == "FILE_NOT_READY"
    # draft products are never public
    assert client.get(API + f"/products/{p['slug']}").status_code == 404


def test_full_publication_flow_and_public_visibility(client):
    editor, pub = _team(client)
    product = publish_product(editor, pub, title="WAEC Mathematics 2025 Solved")
    assert product["status"] == "PUBLISHED"
    r = client.get(API + f"/products/{product['slug']}")
    assert r.status_code == 200 and r.json()["price_kobo"] == 250000 and "status" not in r.json()
    listing = client.get(API + "/products", params={"q": "mathematics"}).json()
    assert listing["total"] == 1 and listing["items"][0]["slug"] == product["slug"]


def test_public_catalogue_sorts_recent_edits_first(client):
    editor, pub = _team(client)
    older = publish_product(editor, pub, title="Earlier preparation pack")
    newer = publish_product(editor, pub, title="Later preparation pack")
    assert pub.patch(f"/admin/products/{older['id']}", {"summary": "Revised material"}).status_code == 200
    response = client.get(API + "/products", params={"sort": "-updated_at"})
    assert response.status_code == 200
    products = response.json()["items"]
    assert [product["id"] for product in products[:2]] == [older["id"], newer["id"]]
    assert products[0]["updated_at"] >= products[1]["updated_at"]


def test_rights_maker_checker(client):
    editor, pub = _team(client)
    p = editor.post("/admin/products", {"title": "Post-UTME Biology", "price_kobo": 100000}).json()
    r = pub.post(f"/admin/products/{p['id']}/rights", {"rights_holder": "Author", "licence_type": "AUTHOR_CONSENT",
                                                       "evidence_reference": "Signed consent #42"})
    r = pub.post(f"/admin/rights/{r.json()['id']}/review", {"decision": "APPROVED"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "MAKER_CHECKER"


def test_rights_revocation_unpublishes(client):
    editor, pub = _team(client)
    product = publish_product(editor, pub)
    rights = pub.get(f"/admin/products/{product['id']}/rights").json()[0]
    assert pub.post(f"/admin/rights/{rights['id']}/review", {"decision": "REVOKED", "note": "licence ended"}).status_code == 200
    assert client.get(API + f"/products/{product['slug']}").status_code == 404


def test_upload_validation(client):
    editor, _ = _team(client)
    p = editor.post("/admin/products", {"title": "Bad Files", "price_kobo": 100000}).json()
    assert upload(editor, p["id"], b"MZ\x90\x00 not a pdf", "evil.pdf").json()["error"]["code"] == "INVALID_PDF_SIGNATURE"
    assert upload(editor, p["id"], make_pdf(), "notes.exe").json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"
    assert upload(editor, p["id"], b"", "x.pdf").status_code == 400
    ok = upload(editor, p["id"], make_pdf(), "../../etc/passwd.pdf")
    assert ok.status_code == 202 and ok.json()["original_filename"] == "passwd.pdf"
    with SessionLocal() as db:
        f = db.get(ProductFile, __import__("uuid").UUID(ok.json()["id"]))
        assert f.object_key.startswith("quarantine/")


def test_product_filters_sorting_and_pagination(client):
    editor, pub = _team(client)
    cat = pub.post("/admin/categories", {"name": "JAMB"}).json()
    for i, price in enumerate([100000, 300000, 200000]):
        publish_product(editor, pub, title=f"JAMB English Pack {i}", price_kobo=price, category_id=cat["id"])
    r = client.get(API + "/products", params={"category": "jamb", "sort": "price_kobo", "page_size": 2}).json()
    assert r["total"] == 3 and [i["price_kobo"] for i in r["items"]] == [100000, 200000]
    r = client.get(API + "/products", params={"max_price_kobo": 150000}).json()
    assert r["total"] == 1
    assert client.get(API + "/products", params={"sort": "secret_column"}).status_code == 422
    assert client.get(API + "/products", params={"page_size": 1000}).status_code == 422


def test_price_change_audited_and_published_edit_restricted(client):
    editor, pub = _team(client)
    product = publish_product(editor, pub)
    assert editor.patch(f"/admin/products/{product['id']}", {"price_kobo": 1}).status_code == 403
    r = pub.patch(f"/admin/products/{product['id']}", {"price_kobo": 300000})
    assert r.status_code == 200 and r.json()["price_kobo"] == 300000
    auditor = make_staff(client, ["audit_reader"])
    assert auditor.get("/admin/audit", params={"action": "catalogue.price_changed"}).json()["total"] == 1


def test_html_sanitisation(client):
    editor, _ = _team(client)
    r = editor.post("/admin/products", {"title": "XSS", "price_kobo": 100000,
                                        "description": "<p onclick='x()'>Hi<script>alert(1)</script>"
                                                       "<a href='javascript:alert(1)'>l</a></p>"})
    d = r.json()["description"]
    assert "script" not in d and "onclick" not in d and "javascript:" not in d


def test_preview_pages(client):
    editor, pub = _team(client)
    product = publish_product(editor, pub, pages=8)
    assert editor.post(f"/admin/products/{product['id']}/previews",
                       {"title": "Sample", "page_from": 1, "page_to": 9}).status_code == 422
    v = editor.post(f"/admin/products/{product['id']}/previews", {"title": "Sample pages", "page_from": 1, "page_to": 2})
    assert v.status_code == 201 and v.json()["has_file"]
    pv = v.json()["id"]
    url = API + f"/products/{product['slug']}/previews/{pv}/pages/1"
    assert client.get(url).status_code == 404  # not approved yet
    pub.post(f"/admin/previews/{pv}/approve")
    r = client.get(url)
    # shown as a watermarked image; the preview PDF itself is never served publicly
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp" and r.content[:4] == b"RIFF"
    assert client.get(API + f"/products/{product['slug']}/previews/{pv}/pages/2").status_code == 200
    assert client.get(API + f"/products/{product['slug']}/previews/{pv}/pages/3").status_code == 404  # outside the preview
    assert client.get(API + f"/products/{product['slug']}/previews/{pv}/file").status_code == 404
    assert pub.get(f"/admin/previews/{pv}/file").content.startswith(b"%PDF")  # staff can still open it
    assert client.get(API + f"/products/{product['slug']}").json()["previews"][0]["title"] == "Sample pages"


def _job(editor, **over):
    body = {"title": "Graduate Trainee Programme", "summary": "Entry-level banking roles", "location": "Lagos",
            "state": "Lagos", "employment_type": "GRADUATE_TRAINEE", "eligibility": "<p>BSc 2:1</p>",
            "application_deadline": (utcnow() + timedelta(days=10)).isoformat(),
            "external_application_url": "https://careers.example.ng/apply"}
    body.update(over)
    r = editor.post("/admin/jobs", body)
    assert r.status_code == 201, r.text
    return r.json()


def test_job_lifecycle_and_revisions(client):
    editor, pub = _team(client)
    job = _job(editor)
    assert client.get(API + "/jobs").json()["total"] == 0
    assert editor.post(f"/admin/jobs/{job['id']}/publish").status_code == 403
    assert pub.post(f"/admin/jobs/{job['id']}/publish").json()["status"] == "PUBLISHED"
    assert client.get(API + "/jobs", params={"q": "banking"}).json()["total"] == 1
    assert editor.patch(f"/admin/jobs/{job['id']}", {"title": "Changed"}).status_code == 403
    assert pub.patch(f"/admin/jobs/{job['id']}", {"title": "Graduate Trainee 2026", "change_note": "year"}).status_code == 200
    revs = pub.get(f"/admin/jobs/{job['id']}/revisions").json()
    assert [r["revision"] for r in revs] == [3, 2, 1] and revs[0]["change_note"] == "year"
    assert client.get(API + f"/jobs/{job['slug']}").json()["title"] == "Graduate Trainee 2026"


def test_job_scheduling_and_expiry(client):
    editor, pub = _team(client)
    job = _job(editor)
    later = (utcnow() + timedelta(hours=2)).isoformat()
    r = pub.post(f"/admin/jobs/{job['id']}/publish", {"publish_at": later})
    assert r.json()["status"] == "SCHEDULED"
    assert client.get(API + f"/jobs/{job['slug']}").status_code == 404
    with SessionLocal() as db:
        from app.modules.content.models import Job

        j = db.get(Job, __import__("uuid").UUID(job["id"]))
        j.publish_at = utcnow() - timedelta(minutes=1)
        db.commit()
        assert run_db(content_service.run_scheduled_publication) == 1
        j = db.get(Job, j.id)
        j.application_deadline = utcnow() - timedelta(minutes=1)
        db.commit()
        assert run_db(content_service.expire_jobs) == 1
    assert client.get(API + "/jobs").json()["total"] == 0
    assert client.get(API + "/jobs", params={"include_expired": True}).json()["items"][0]["is_expired"] is True


def test_job_url_must_be_https_and_deadline_future(client):
    editor, pub = _team(client)
    r = editor.post("/admin/jobs", {"title": "Phish", "external_application_url": "http://evil.example"})
    assert r.status_code == 422
    job = _job(editor, application_deadline=(utcnow() - timedelta(days=1)).isoformat())
    assert pub.post(f"/admin/jobs/{job['id']}/publish").json()["error"]["code"] == "DEADLINE_PASSED"


def test_pages(client):
    editor, pub = _team(client)
    page = editor.post("/admin/pages", {"title": "Terms of Service", "slug": "terms", "body": "<h2>Terms</h2>"}).json()
    assert client.get(API + "/pages/terms").status_code == 404
    assert editor.post(f"/admin/pages/{page['id']}/publish").status_code == 403
    pub.post(f"/admin/pages/{page['id']}/publish")
    assert client.get(API + "/pages/terms").json()["title"] == "Terms of Service"


def test_unified_search(client):
    editor, pub = _team(client)
    publish_product(editor, pub, title="Accounting Aptitude Test Practice")
    job = _job(editor, title="Accounting Officer", summary="Accounting role in Abuja")
    pub.post(f"/admin/jobs/{job['id']}/publish")
    r = client.get(API + "/search", params={"q": "accounting"}).json()
    assert r["total"] == 2 and {h["type"] for h in r["items"]} == {"product", "job"}
    assert client.get(API + "/search", params={"q": "accounting", "type": "jobs"}).json()["total"] == 1
    assert client.get(API + "/search", params={"q": "'; DROP TABLE products; --"}).status_code == 200
