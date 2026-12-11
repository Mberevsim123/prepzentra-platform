"""Admin deletes: allowed when nothing depends on the record, refused with a clear 409 otherwise, always audited."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from app.core.time import utcnow
from tests.db import SessionLocal
from tests.factories import publish_product
from tests.finance import catalogue, key, pay
from tests.helpers import make_customer, make_staff


def _audited(action: str, resource_id: str) -> bool:
    with SessionLocal() as db:
        return bool(db.scalar(text("SELECT count(*) FROM audit_events WHERE action = :a AND resource_id = :r"),
                              {"a": action, "r": resource_id}))


def _in_use(r, *words: str) -> None:
    assert r.status_code == 409, r.text
    err = r.json()["error"]
    assert err["code"] == "IN_USE"
    for w in words:
        assert w in err["message"], err["message"]


def test_material_delete_only_until_sold(client):
    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    draft = editor.post("/admin/products", {"title": "Draft pack", "summary": "s", "price_kobo": 100_000}).json()
    assert editor.delete(f"/admin/products/{draft['id']}").status_code == 403  # editors can't delete
    live = publish_product(editor, publisher)  # files, rights and previews attached
    for p in (draft, live):
        assert publisher.delete(f"/admin/products/{p['id']}").status_code == 204
        assert publisher.get(f"/admin/products/{p['id']}").status_code == 404
        assert _audited("catalogue.product_deleted", p["id"])
    with SessionLocal() as db:
        assert not db.scalar(text("SELECT count(*) FROM product_files WHERE product_id = :p"), {"p": live["id"]})

    (sold,) = catalogue(client)
    pay(client, make_customer(client), [sold])
    _in_use(publisher.delete(f"/admin/products/{sold['id']}"), "1 order", "Archive it instead")
    assert publisher.post(f"/admin/products/{sold['id']}/archive").status_code == 200


def test_taxonomy_deletes_refuse_records_in_use(client):
    pub = make_staff(client, ["publisher"])
    used = pub.post("/admin/categories", {"name": "Delete Used Cat"}).json()
    child = pub.post("/admin/categories", {"name": "Delete Child", "parent_id": used["id"]}).json()
    _in_use(pub.delete(f"/admin/categories/{used['id']}"), "1 subcategory")
    assert pub.delete(f"/admin/categories/{child['id']}").status_code == 204
    assert pub.delete(f"/admin/categories/{used['id']}").status_code == 204
    assert _audited("catalogue.category_deleted", used["id"])

    emp = pub.post("/admin/employers", {"name": "Delete Test Employer"}).json()
    editor = make_staff(client, ["editor"])
    job = editor.post("/admin/jobs", {"title": "Trainee", "summary": "s", "employer_id": emp["id"],
                                      "application_deadline": (utcnow() + timedelta(days=5)).isoformat(),
                                      "external_application_url": "https://careers.example.ng/apply"}).json()
    _in_use(pub.delete(f"/admin/employers/{emp['id']}"), "1 job post")
    assert pub.delete(f"/admin/jobs/{job['id']}").status_code == 204
    assert pub.delete(f"/admin/employers/{emp['id']}").status_code == 204

    inst = pub.post("/admin/institutions", {"name": "Delete Test School"}).json()
    assert pub.delete(f"/admin/institutions/{inst['id']}").status_code == 204
    assert pub.delete(f"/admin/institutions/{inst['id']}").status_code == 404


def test_content_deletes(client):
    pub = make_staff(client, ["publisher"])
    topic = pub.post("/admin/job-categories", {"name": "Delete Topic"}).json()
    job = pub.post("/admin/jobs", {"title": "Post", "summary": "s", "job_category_id": topic["id"],
                                   "application_deadline": (utcnow() + timedelta(days=5)).isoformat(),
                                   "external_application_url": "https://careers.example.ng/apply"}).json()
    assert pub.post(f"/admin/jobs/{job['id']}/publish").status_code == 200
    _in_use(pub.delete(f"/admin/job-categories/{topic['id']}"), "1 post")
    assert pub.delete(f"/admin/jobs/{job['id']}").status_code == 204
    assert pub.get(f"/admin/jobs/{job['id']}").status_code == 404
    assert _audited("content.job_deleted", job["id"])
    assert pub.delete(f"/admin/job-categories/{topic['id']}").status_code == 204

    page = pub.post("/admin/pages", {"title": "Temporary page", "slug": "temporary-page", "body": "<p>x</p>"}).json()
    assert make_staff(client, ["editor"]).delete(f"/admin/pages/{page['id']}").status_code == 403
    assert pub.delete(f"/admin/pages/{page['id']}").status_code == 204
    assert _audited("content.page_deleted", page["id"])


def test_discount_delete_only_while_unused(client):
    (p,) = catalogue(client)
    fin = make_staff(client, ["finance_officer"])
    unused = fin.post("/admin/discounts", {"code": "gone10", "kind": "PERCENT", "value": 10}).json()
    assert fin.delete(f"/admin/discounts/{unused['id']}").status_code == 204
    used = fin.post("/admin/discounts", {"code": "kept10", "kind": "PERCENT", "value": 10}).json()
    c = make_customer(client)
    c.post("/cart/items", {"product_id": p["id"]})
    c.put("/cart/discount", {"code": "KEPT10"})
    assert c.post("/checkout", {}, idem=key()).status_code == 201
    _in_use(fin.delete(f"/admin/discounts/{used['id']}"), "1 order", "set it to inactive")


def test_agent_records(client):
    owner = make_staff(client, ["super_admin"])
    src = owner.post("/admin/agents/research/sources", {"name": "Delete source", "url": "https://www.jamb.gov.ng/delete-test",
                                                        "category": "admissions"})
    assert src.status_code == 201, src.text
    assert owner.delete(f"/admin/agents/research/sources/{src.json()['id']}").status_code == 204
    owner.step_up()
    r = owner.delete("/admin/agents/registry/operations")
    assert r.status_code == 403 and r.json()["error"]["code"] == "BUILTIN_AGENT"
