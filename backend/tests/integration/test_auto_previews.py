"""Live materials with a PDF get an automatic, approved preview of their opening pages."""

from app.workers.tasks import ensure_previews, run_job
from tests.factories import publish_product
from tests.helpers import make_staff

API = "/api/v1"


def test_live_material_gets_one_automatic_preview(client):
    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    product = publish_product(editor, publisher, pages=12)
    assert client.get(API + f"/products/{product['slug']}").json()["previews"] == []

    assert run_job(ensure_previews) >= 1
    previews = client.get(API + f"/products/{product['slug']}").json()["previews"]
    assert len(previews) == 1
    pv = previews[0]
    assert (pv["page_from"], pv["page_to"], pv["has_file"]) == (1, 3, True)  # 12 pages -> the first 3

    # idempotent: a material that already has a preview is left alone
    run_job(ensure_previews)
    assert len(client.get(API + f"/products/{product['slug']}").json()["previews"]) == 1
