"""Transaction operations for the file-intake workflow."""

from sqlalchemy.orm import Session


def commit(db: Session) -> None:
    db.commit()


def rollback(db: Session) -> None:
    db.rollback()


def pending_file_id(db: Session):
    """Claim one product and file in the same order as catalogue mutations."""
    from sqlalchemy import exists, select

    from app.modules.catalogue.models import Product, ProductFile

    product_id = db.scalar(
        select(Product.id)
        .where(exists().where(ProductFile.product_id == Product.id, ProductFile.scan_status == "pending"))
        .order_by(Product.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if product_id is None:
        return None
    return db.scalar(
        select(ProductFile.id)
        .where(ProductFile.product_id == product_id, ProductFile.scan_status == "pending")
        .order_by(ProductFile.created_at, ProductFile.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )


def list_files(db: Session, product_id, offset: int, limit: int):
    from sqlalchemy import select

    from app.modules.catalogue.models import ProductFile

    return list(db.scalars(
        select(ProductFile)
        .where(ProductFile.product_id == product_id)
        .order_by(ProductFile.version.desc())
        .offset(offset)
        .limit(limit)
    ))
