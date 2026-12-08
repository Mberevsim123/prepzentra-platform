"""All catalogue persistence and queries live here."""

from sqlalchemy import exists, select

from app.modules.catalogue.models import Category, Product, ProductFile, RightsRecord


def get(db, kind, item_id, *, lock=False):
    query = select(kind).where(kind.id == item_id)
    return db.scalar(
        query.with_for_update().execution_options(populate_existing=True) if lock else query
    )


def get_by_slug(db, kind, slug):
    return db.scalar(select(kind).where(kind.slug == slug))


def latest_rights(db, product_id):
    return db.scalar(
        select(RightsRecord)
        .where(RightsRecord.product_id == product_id)
        .order_by(RightsRecord.sequence.desc())
        .limit(1)
    )


def clean_file_exists(db, product_id):
    latest = db.scalar(
        select(ProductFile)
        .where(ProductFile.product_id == product_id)
        .order_by(ProductFile.version.desc())
        .limit(1)
    )
    return bool(latest and latest.scan_status == "clean" and latest.sanitized)


def public_product_filter():
    latest_status = (
        select(RightsRecord.status)
        .where(RightsRecord.product_id == Product.id)
        .order_by(RightsRecord.sequence.desc())
        .limit(1)
        .scalar_subquery()
    )
    latest_version = (
        select(ProductFile.version)
        .where(ProductFile.product_id == Product.id)
        .order_by(ProductFile.version.desc())
        .limit(1)
        .correlate(Product)
        .scalar_subquery()
    )
    file_exists = exists().where(
        ProductFile.product_id == Product.id,
        ProductFile.version == latest_version,
        ProductFile.scan_status == "clean",
        ProductFile.sanitized.is_(True),
    )
    return (Product.status == "published", latest_status == "licensed", file_exists)


def list_items(db, kind, offset, limit, *, public=False):
    query = select(kind)
    if public and kind is Product:
        query = query.where(*public_product_filter())
    return list(db.scalars(query.order_by(kind.id).offset(offset).limit(limit)))


def public_product_by_slug(db, slug):
    return db.scalar(select(Product).where(Product.slug == slug, *public_product_filter()))


def add(db, entity):
    db.add(entity)


def delete(db, entity):
    db.delete(entity)


def commit(db):
    db.commit()


def rollback(db):
    db.rollback()


def parent(db, category_id):
    return db.get(Category, category_id)


def next_file_version(db, product_id):
    from sqlalchemy import func

    return (
        db.scalar(select(func.max(ProductFile.version)).where(ProductFile.product_id == product_id))
        or 0
    ) + 1


def flush(db):
    db.flush()


def search_products(db, query, offset, limit):
    from sqlalchemy import func, literal_column

    vector = func.to_tsvector(
        literal_column("'english'::regconfig"),
        Product.title + literal_column("' '") + Product.description,
    )
    statement = (
        select(Product)
        .where(*public_product_filter(), vector.op("@@")(func.plainto_tsquery("english", query)))
        .order_by(Product.title.collate("C"), Product.id)
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement))


def lock_category_tree(db):
    # Serializes parent changes so two concurrent updates cannot form a cycle.
    from sqlalchemy import text

    db.execute(text("SELECT pg_advisory_xact_lock(1887064731)"))
