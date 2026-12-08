"""Database operations for retryable uploads."""

import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from podflow.persistence.db.models.knowledge import Resource
from podflow.persistence.db.models.storage_operation import StorageOperation


async def _lock_digest(db: AsyncSession, owner_id: uuid.UUID, digest: str) -> None:
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"{owner_id}:{digest}"},
    )


async def reserve_upload(
    db: AsyncSession, owner_id: uuid.UUID, digest: str, size: int
) -> StorageOperation:
    """Reserve one immutable key before making a Storage request."""
    await _lock_digest(db, owner_id, digest)
    existing = (await db.execute(select(Resource).where(
        Resource.owner_id == owner_id,
        Resource.kind == "upload",
        Resource.metadata_json["sha256"].astext == digest,
    ))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(409, "This file is already registered")
    operation = (await db.execute(select(StorageOperation).where(
        StorageOperation.owner_id == owner_id,
        StorageOperation.kind == "upload",
        StorageOperation.status == "pending",
        StorageOperation.content_hash == digest,
    ).with_for_update())).scalar_one_or_none()
    if operation is not None:
        if operation.expected_size != size:
            raise HTTPException(409, "Upload content does not match the existing operation")
        now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        operation.lease_expires_at = now + timedelta(minutes=5)
        return operation
    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    operation = StorageOperation(
        id=uuid.uuid4(), owner_id=owner_id, kind="upload", status="pending",
        storage_path=f"{owner_id}/{uuid.uuid4()}", content_hash=digest,
        expected_size=size, lease_expires_at=now + timedelta(minutes=5),
    )
    db.add(operation)
    await db.flush()
    return operation


async def finalize_upload(
    db: AsyncSession, owner_id: uuid.UUID, operation_id: uuid.UUID, digest: str, filename: str
) -> Resource:
    """Atomically associate a verified object with one owner-scoped resource."""
    await _lock_digest(db, owner_id, digest)
    operation = (await db.execute(select(StorageOperation).where(
        StorageOperation.id == operation_id, StorageOperation.owner_id == owner_id,
        StorageOperation.kind == "upload", StorageOperation.content_hash == digest,
    ).with_for_update())).scalar_one_or_none()
    if operation is None or operation.status == "aborted":
        raise HTTPException(409, "Upload operation is no longer active")
    existing = (await db.execute(select(Resource).where(
        Resource.owner_id == owner_id, Resource.kind == "upload",
        Resource.metadata_json["sha256"].astext == digest,
    ))).scalar_one_or_none()
    if existing is not None:
        if operation.resource_id == existing.id and operation.status == "completed":
            return existing
        raise HTTPException(409, "This file is already registered")
    if operation.status != "pending":
        raise HTTPException(409, "Upload operation is no longer active")
    resource = Resource(
        id=uuid.uuid4(), owner_id=owner_id, kind="upload", title=filename,
        metadata_json={"sha256": digest, "storage_path": operation.storage_path},
    )
    db.add(resource)
    operation.status = "completed"
    operation.resource_id = resource.id
    await db.flush()
    return resource


async def prepare_deletion(
    db: AsyncSession, owner_id: uuid.UUID, resource_id: uuid.UUID
) -> StorageOperation | None:
    """Delete the resource and record its old object key in the same transaction."""
    resource = (await db.execute(select(Resource).where(
        Resource.id == resource_id, Resource.owner_id == owner_id,
    ).with_for_update())).scalar_one_or_none()
    if resource is None:
        operation = (await db.execute(select(StorageOperation).where(
            StorageOperation.owner_id == owner_id, StorageOperation.kind == "delete",
            StorageOperation.resource_id == resource_id,
        ))).scalar_one_or_none()
        if operation is None:
            raise HTTPException(404, "Resource not found")
        return operation
    operation = None
    if resource.kind == "upload":
        path = resource.metadata_json.get("storage_path")
        if not isinstance(path, str) or not path.startswith(f"{owner_id}/"):
            raise HTTPException(500, "Invalid file storage reference")
        other_reference = (await db.execute(select(Resource.id).where(
            Resource.id != resource_id,
            Resource.owner_id == owner_id,
            Resource.kind == "upload",
            Resource.metadata_json["storage_path"].astext == path,
        ).limit(1))).scalar_one_or_none()
        if other_reference is None:
            operation = StorageOperation(
                id=uuid.uuid4(), owner_id=owner_id, resource_id=resource_id,
                kind="delete", status="pending", storage_path=path,
            )
            db.add(operation)
    await db.execute(
        delete(Resource).where(Resource.id == resource_id, Resource.owner_id == owner_id)
    )
    await db.flush()
    return operation


async def complete_deletion(
    db: AsyncSession, owner_id: uuid.UUID, operation_id: uuid.UUID
) -> None:
    operation = (await db.execute(select(StorageOperation).where(
        StorageOperation.id == operation_id, StorageOperation.owner_id == owner_id,
        StorageOperation.kind == "delete",
    ).with_for_update())).scalar_one_or_none()
    if operation is not None and operation.status == "pending":
        operation.status = "completed"
        await db.flush()
