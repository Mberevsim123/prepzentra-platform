"""Administrative file metadata. Storage keys are never returned."""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FileMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    version: int
    size_bytes: int
    scan_status: str
    sanitized: bool
    created_at: datetime
