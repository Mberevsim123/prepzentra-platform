from sqlalchemy.orm import Session

from app.modules.identity import repository
from app.modules.identity.errors import IdentityError


def require_permission(db: Session, session, permission: str) -> None:
    if not session.mfa_verified or not repository.has_permission(db, session.user_id, permission):
        raise IdentityError(403, "Forbidden")
