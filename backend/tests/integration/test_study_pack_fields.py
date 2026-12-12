"""Study-pack editor fields: slug, content blocks, extra categories and SEO."""
from __future__ import annotations

from tests.factories import publish_product
from tests.helpers import API, make_staff


def test_content_fields_round_trip_and_are_cleaned(client):
    ed = make_staff(client, ["editor"])
    cat = make_staff(client, ["publisher"]).post("/admin/categories", {"name": "Banking Tests"}).json()
    body = {
        "title": "Access Bank Aptitude Pack", "price_kobo": 500000, "slug": "access-bank-aptitude",
        "product_type": "past_questions",
        "highlights": ["  Real exam format ", "real exam format", "<b>Worked answers</b>"],
        "exam_overview": {"intro": "Timed CBT.", "stats": [{"label": "Duration", "value": "60 min"}],
                          "question_types": ["Numerical", "Verbal"]},
        "faqs": [{"question": "Is it updated?", "answer": "Yes, every quarter."}],
        "tags": ["Banking", "banking", "SHL"], "also_category_ids": [cat["id"]],
        "seo_title": "Access Bank Aptitude Test Prep", "meta_description": "Practise real-format questions.",
        "focus_keyword": "access bank aptitude test", "noindex": True,
    }
    p = ed.post("/admin/products", body).json()
    assert p["slug"] == "access-bank-aptitude" and p["product_type"] == "past_questions"
    assert p["highlights"] == ["Real exam format", "Worked answers"]  # trimmed, de-duplicated, tags stripped
    assert p["tags"] == ["banking", "shl"]
    assert p["exam_overview"]["stats"] == [{"label": "Duration", "value": "60 min"}]
    assert p["faqs"][0]["answer"] == "Yes, every quarter." and p["noindex"] is True
    assert [c["slug"] for c in p["also_categories"]] == ["banking-tests"]
    # a duplicate slug is refused, an unchanged one is fine, an unset field is left alone
    r = ed.post("/admin/products", {"title": "Another", "price_kobo": 100000, "slug": "access-bank-aptitude"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "SLUG_TAKEN"
    r = ed.patch(f"/admin/products/{p['id']}", {"slug": "access-bank-aptitude", "summary": "New"})
    assert r.status_code == 200 and r.json()["tags"] == ["banking", "shl"]
    assert ed.patch(f"/admin/products/{p['id']}", {"slug": "Bad Slug!"}).status_code == 422
    assert ed.patch(f"/admin/products/{p['id']}", {"canonical_url": "http://x.com"}).status_code == 422


def test_also_listed_in_category_filter(client):
    ed, pub = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    extra = pub.post("/admin/categories", {"name": "Graduate Trainee"}).json()
    product = publish_product(ed, pub, title="Bank Graduate Trainee Pack")
    pub.patch(f"/admin/products/{product['id']}", {"also_category_ids": [extra["id"]]})
    listing = client.get(API + "/products", params={"category": "graduate-trainee"}).json()
    assert [i["slug"] for i in listing["items"]] == [product["slug"]]
    assert listing["items"][0]["also_categories"][0]["name"] == "Graduate Trainee"
