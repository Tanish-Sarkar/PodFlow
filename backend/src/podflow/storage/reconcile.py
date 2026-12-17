"""Retry durable deletions with an explicitly authorized operator credential."""

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from podflow.persistence.db.models.knowledge import Resource
from podflow.persistence.db.models.storage_operation import StorageOperation
from podflow.security.upload_storage import StorageRemovalUnconfirmed, storage_request

UPLOAD_GRACE = timedelta(minutes=10)


async def _require_operator(db: AsyncSession, authorization: str, apply: bool, limit: int) -> None:
    if limit < 1 or limit > 1000:
        raise ValueError("limit must be between 1 and 1000")
    if apply and not authorization.startswith("Bearer "):
        raise ValueError("an authorized Storage bearer token is required")
    privileged = (await db.execute(text(
        "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
    ))).scalar_one()
    if not privileged:
        raise PermissionError("reconciliation requires a database role that can see all owners")


async def retry_pending_deletions(
    db: AsyncSession, authorization: str, *, apply: bool = False, limit: int = 100,
    confirm_storage_project: bool = False,
) -> dict[str, int]:
    """Inspect pending deletes and optionally retry safe candidates in the caller transaction.

    The database identity must be able to see all resources and operations. The
    Storage credential must be authorized for every object being reconciled.
    """
    await _require_operator(db, authorization, apply, limit)
    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    operations = (await db.execute(
        select(StorageOperation)
        .where(StorageOperation.kind == "delete", StorageOperation.status == "pending")
        .order_by(StorageOperation.created_at, StorageOperation.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )).scalars().all()
    counts = {"pending": len(operations), "eligible": 0, "removed": 0,
              "confirmed_absent": 0, "failed": 0}
    for operation in operations:
        reference = (await db.execute(select(Resource.id).where(
            Resource.kind == "upload",
            Resource.metadata_json["storage_path"].astext == operation.storage_path,
        ).limit(1))).scalar_one_or_none()
        active_upload = (await db.execute(select(StorageOperation.id).where(
            StorageOperation.kind == "upload",
            StorageOperation.storage_path == operation.storage_path,
            or_(
                StorageOperation.status == "pending",
                StorageOperation.lease_expires_at > now - UPLOAD_GRACE,
            ),
        ).limit(1))).scalar_one_or_none()
        if reference is not None or active_upload is not None:
            continue
        if operation.created_at > now - UPLOAD_GRACE:
            continue
        counts["eligible"] += 1
        if not apply:
            continue
        operation.attempt_count += 1
        try:
            await storage_request("DELETE", operation.storage_path, authorization)
        except StorageRemovalUnconfirmed:
            # Only an operator who verified that this database belongs to the
            # configured Storage project can use its metadata as evidence.
            absent = False
            if confirm_storage_project:
                absent = (await db.execute(text("""
                    SELECT EXISTS (SELECT 1 FROM storage.buckets WHERE id = 'resource-files')
                       AND NOT EXISTS (
                           SELECT 1 FROM storage.objects
                           WHERE bucket_id = 'resource-files' AND name = :path
                       )
                """), {"path": operation.storage_path})).scalar_one()
            if absent:
                operation.status = "completed"
                operation.last_error_code = None
                counts["confirmed_absent"] += 1
            else:
                operation.last_error_code = "storage_request_failed"
                counts["failed"] += 1
        except HTTPException:
            operation.last_error_code = "storage_request_failed"
            counts["failed"] += 1
        else:
            operation.status = "completed"
            operation.last_error_code = None
            counts["removed"] += 1
    await db.flush()
    return counts


async def retry_abandoned_uploads(
    db: AsyncSession, authorization: str, *, apply: bool = False, limit: int = 100
) -> dict[str, int]:
    """Remove stale intent objects while retaining tombstones for late writes."""
    await _require_operator(db, authorization, apply, limit)
    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    operations = (await db.execute(
        select(StorageOperation)
        .where(
            StorageOperation.kind == "upload",
            StorageOperation.status.in_(["pending", "aborted"]),
            StorageOperation.created_at <= now - UPLOAD_GRACE,
            or_(
                StorageOperation.lease_expires_at.is_(None),
                StorageOperation.lease_expires_at <= now - UPLOAD_GRACE,
            ),
        )
        .order_by(StorageOperation.created_at, StorageOperation.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )).scalars().all()
    counts = {"candidates": len(operations), "eligible": 0, "removed": 0, "failed": 0}
    for operation in operations:
        reference = (await db.execute(select(Resource.id).where(
            Resource.kind == "upload",
            Resource.metadata_json["storage_path"].astext == operation.storage_path,
        ).limit(1))).scalar_one_or_none()
        if reference is not None:
            continue
        counts["eligible"] += 1
        if not apply:
            continue
        operation.attempt_count += 1
        try:
            await storage_request("DELETE", operation.storage_path, authorization)
        except HTTPException:
            operation.last_error_code = "storage_request_failed"
            counts["failed"] += 1
        else:
            operation.status = "aborted"
            operation.last_error_code = None
            counts["removed"] += 1
    await db.flush()
    return counts
