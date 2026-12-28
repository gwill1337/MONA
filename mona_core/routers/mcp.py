import hashlib
import logging
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from mona_core.db.tables import ApiKey
from mona_core.schemas.mcp import ApiKeyCreate, ApiKeyInfo, ApiKeyIssued, ApiKeyUpdate
from mona_core.security import (
    admin_router,
    get_db,
)

logger = logging.getLogger(__name__)


@admin_router.get("/mcp", response_model=list[ApiKeyInfo])
def list_api_keys(db: Session = Depends(get_db)) -> Sequence[ApiKey]:
    return db.scalars(select(ApiKey).order_by(ApiKey.id.desc())).all()


@admin_router.post("/mcp")
def create_api_key(body: ApiKeyCreate, db: Session = Depends(get_db)) -> ApiKeyIssued:
    api_key = f"mona_api_{secrets.token_urlsafe(32)}"
    api_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    key = ApiKey(key_hash=api_hash, **body.model_dump())
    db.add(key)
    try:
        db.commit()
        db.refresh(key)
    except Exception:
        db.rollback()
        logger.exception("Failed to create MCP API key")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Server error"
        )
    logger.info("API key created")
    return ApiKeyIssued(**ApiKeyInfo.model_validate(key).model_dump(), api_key=api_key)


def key_for_update(db: Session, key_id: int) -> ApiKey:
    key = db.get(ApiKey, key_id, with_for_update=True)
    if key is None:
        raise HTTPException(404, "API key not found")
    return key


@admin_router.patch("/mcp/{key_id}", response_model=ApiKeyInfo)
def update_api_key(
    key_id: int, body: ApiKeyUpdate, db: Session = Depends(get_db)
) -> ApiKey:
    key = key_for_update(db, key_id)
    if key.status != "active":
        raise HTTPException(409, "Only active API keys can be changed")
    key.write_access = body.write_access
    db.commit()
    return key


@admin_router.post("/mcp/{key_id}/revoke", response_model=ApiKeyInfo)
def revoke_api_key(key_id: int, db: Session = Depends(get_db)) -> ApiKey:
    key = key_for_update(db, key_id)
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        db.commit()
    return key
