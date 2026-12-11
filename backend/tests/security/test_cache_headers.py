"""Only anonymous catalogue reads may be cached publicly; anything personal or failed stays `no-store`."""

from __future__ import annotations

from tests.finance import catalogue
from tests.helpers import API, make_customer

PUBLIC = "public, max-age=60, stale-while-revalidate=300"


def test_public_catalogue_reads_are_cacheable(client):
    (p,) = catalogue(client)
    for path in ("/products", f"/products/{p['slug']}", "/categories", "/institutions", "/employers", "/jobs",
                 "/job-categories", "/search?q=waec"):
        r = client.get(API + path)
        assert r.status_code == 200, path
        assert r.headers["cache-control"] == PUBLIC, path


def test_personal_failed_and_unsafe_responses_are_never_cached(client):
    c = make_customer(client)
    for path in ("/me", "/cart", "/me/orders"):
        assert c.get(path).headers["cache-control"] == "no-store", path
    assert client.get(API + "/products/does-not-exist").headers["cache-control"] == "no-store"
    assert client.get(API + "/pages/does-not-exist").headers["cache-control"] == "no-store"
    r = c.post("/cart/items", {"product_id": "00000000-0000-0000-0000-000000000000"})
    assert r.headers["cache-control"] == "no-store"
