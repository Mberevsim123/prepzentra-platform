"""Search across the public interfaces of the catalogue and content modules."""

from sqlalchemy.orm import Session

from app.modules.catalogue import service as catalogue
from app.modules.content import service as content


def search(db: Session, query: str, limit: int, offset: int):
    # Each source is sorted by the same key. Its first offset+limit entries are
    # sufficient for a globally paginated merge without exposing unpublished rows.
    count = offset + limit
    products = catalogue.search_products(db, query, 0, count)
    jobs = content.search_jobs(db, query, count, 0)
    pages = content.search_pages(db, query, count, 0)
    results = [
        {"type": "product", "id": str(item.id), "slug": item.slug, "title": item.title}
        for item in products
    ]
    results.extend(
        {"type": "job", "id": str(item["id"]), "slug": item["slug"], "title": item["title"]}
        for item in jobs
    )
    results.extend(
        {"type": "page", "id": str(item["id"]), "slug": item["slug"], "title": item["title"]}
        for item in pages
    )
    results.sort(key=lambda item: (item["title"], item["id"], item["type"]))
    return {"items": results[offset : offset + limit], "limit": limit, "offset": offset}
