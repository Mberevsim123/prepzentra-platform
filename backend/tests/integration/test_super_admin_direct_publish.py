"""The super admin publishes in one step (owner's decision, SUPER_ADMIN_DIRECT_PUBLISH): upload → publish, with
rights self-certified and audited. The malware scan is never skipped, and every other role keeps maker-checker."""

from __future__ import annotations

from app.core.config import settings
from app.integrations.scanning.scanner import EICAR
from tests.factories import make_pdf, upload
from tests.helpers import API, drain, make_staff


def _owner(client):
    return make_staff(client, ["super_admin"])


def _draft(staff, title="School of Nursing Entrance Practice"):
    r = staff.post("/admin/products", {"title": title, "price_kobo": 550_000})
    assert r.status_code == 201, r.text
    return r.json()


def test_super_admin_uploads_and_publishes_in_one_step(client):
    owner = _owner(client)
    p = _draft(owner)
    assert upload(owner, p["id"], make_pdf(3)).status_code == 202
    drain()  # background scan + sanitise
    r = owner.post(f"/admin/products/{p['id']}/publish")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PUBLISHED" and r.json()["current_file_id"]
    assert client.get(API + f"/products/{p['slug']}").status_code == 200
    rights = owner.get(f"/admin/products/{p['id']}/rights").json()
    assert len(rights) == 1 and rights[0]["status"] == "APPROVED"
    assert rights[0]["evidence_reference"] == "Published directly by the super administrator"
    actions = {e["action"] for e in owner.get("/admin/audit", params={"resource_type": "rights_record"}).json()["items"]}
    assert "catalogue.rights_self_certified" in actions


def test_direct_publish_explains_missing_or_scanning_file(client):
    owner = _owner(client)
    p = _draft(owner)
    r = owner.post(f"/admin/products/{p['id']}/publish")
    assert r.status_code == 409 and r.json()["error"]["code"] == "FILE_REQUIRED"
    upload(owner, p["id"])
    r = owner.post(f"/admin/products/{p['id']}/publish")  # scan not run yet
    assert r.status_code == 409 and r.json()["error"]["code"] == "FILE_SCANNING"


def test_direct_publish_never_skips_the_scan(client):
    data = make_pdf(extra=b"% " + EICAR)
    owner = _owner(client)
    p = _draft(owner)
    upload(owner, p["id"], data)
    drain()
    r = owner.post(f"/admin/products/{p['id']}/publish")
    assert r.status_code == 409 and r.json()["error"]["code"] == "FILE_NOT_CLEAN"
    assert client.get(API + f"/products/{p['slug']}").status_code == 404


def test_super_admin_may_approve_own_rights_record(client):
    owner = _owner(client)
    p = _draft(owner)
    r = owner.post(f"/admin/products/{p['id']}/rights",
                   {"rights_holder": "Author", "licence_type": "AUTHOR_CONSENT", "evidence_reference": "Consent #7"})
    r = owner.post(f"/admin/rights/{r.json()['id']}/review", {"decision": "APPROVED"})
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"


def test_other_publishers_keep_maker_checker_and_switch_off_restores_it(client, monkeypatch):
    editor, pub = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    p = _draft(editor)
    upload(editor, p["id"])
    drain()
    r = pub.post(f"/admin/products/{p['id']}/publish")
    assert r.status_code == 409 and r.json()["error"]["code"] == "PUBLICATION_BLOCKED"

    monkeypatch.setattr(settings, "SUPER_ADMIN_DIRECT_PUBLISH", False)
    owner = _owner(client)
    q = _draft(owner, "Second pack")
    upload(owner, q["id"])
    drain()
    r = owner.post(f"/admin/products/{q['id']}/publish")
    assert r.status_code == 409 and r.json()["error"]["code"] == "PUBLICATION_BLOCKED"
