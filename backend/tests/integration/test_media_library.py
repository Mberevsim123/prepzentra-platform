"""Admin media library: every cover, PDF version and preview in one list, read-only and staff-only."""

from __future__ import annotations

from tests.factories import make_pdf, upload
from tests.helpers import API, drain, make_customer, make_staff

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
       b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def test_media_library_lists_every_kind_and_filters(client):
    owner = make_staff(client, ["super_admin"])
    p = owner.post("/admin/products", {"title": "Media Pack", "price_kobo": 100_000}).json()
    upload(owner, p["id"], make_pdf(3))
    drain()
    r = owner.put(f"/admin/products/{p['id']}/image", files={"file": ("cover.png", PNG, "image/png")})
    assert r.status_code == 200, r.text

    lib = owner.get("/admin/media").json()
    kinds = {i["kind"] for i in lib["items"]}
    assert {"cover", "pdf"} <= kinds and lib["summary"]["covers"] >= 1 and lib["summary"]["pdfs"] >= 1
    pdf = next(i for i in lib["items"] if i["kind"] == "pdf")
    assert pdf["product_title"] == "Media Pack" and pdf["size_bytes"] > 0 and pdf["url"]

    only = owner.get("/admin/media", params={"kind": "cover"}).json()
    assert only["items"] and all(i["kind"] == "cover" for i in only["items"])
    assert owner.get("/admin/media", params={"q": "no-such-thing"}).json()["total"] == 0

    # Draft covers are viewable by staff (the public image route only serves published materials).
    cover = owner.get(f"/admin/products/{p['id']}/image")
    assert cover.status_code == 200 and cover.headers["content-type"] == "image/png"


def test_media_library_is_staff_only(client):
    assert client.get(API + "/admin/media").status_code == 401
    assert make_customer(client).get("/admin/media").status_code == 403
