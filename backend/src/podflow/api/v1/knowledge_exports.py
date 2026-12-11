"""Owner-scoped exports for immutable knowledge artifact versions."""

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from podflow.api.dependencies.auth import get_current_user, get_verified_subject
from podflow.core.config import get_settings
from podflow.knowledge.document import build_document
from podflow.knowledge.docx_export import render_docx
from podflow.knowledge.markdown_export import render_markdown
from podflow.knowledge.pdf_export import PdfConversionError, convert_docx_to_pdf
from podflow.persistence.db.models.knowledge import ArtifactVersion, KnowledgeArtifact
from podflow.persistence.db.models.user import UserProfile
from podflow.persistence.db.session import get_db, owner_transaction
from podflow.schemas.knowledge_artifact import KnowledgeArtifactContent

router = APIRouter(prefix="/api/v1/artifacts", tags=["knowledge-exports"])


@router.get("/{artifact_id}/versions/{version_id}/export/pdf")
async def export_artifact_pdf(
    artifact_id: uuid.UUID,
    version_id: uuid.UUID,
    owner_id: uuid.UUID = Depends(get_verified_subject),
) -> Response:
    async with owner_transaction(owner_id) as db:
        result = await db.execute(
            select(ArtifactVersion)
            .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
            .where(
                ArtifactVersion.id == version_id,
                ArtifactVersion.artifact_id == artifact_id,
                KnowledgeArtifact.owner_id == owner_id,
            )
        )
        version = result.scalar_one_or_none()
        if version is None:
            raise HTTPException(404, "Artifact version not found")
        try:
            content = KnowledgeArtifactContent.model_validate(version.content)
        except ValidationError:
            raise HTTPException(409, "Artifact version cannot be exported as PDF") from None
        version_number = version.version_number
    try:
        word_bytes = render_docx(build_document(content, str(version_id)))
        pdf_bytes = await convert_docx_to_pdf(word_bytes, get_settings().libreoffice_path)
    except PdfConversionError as exc:
        raise HTTPException(503, exc.code, headers={"Cache-Control": "private, no-store"}) from None
    filename = quote(f"{content.title[:80]}-v{version_number}.pdf", safe="")
    return Response(content=pdf_bytes, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store",
        "Content-Disposition": (
            f"attachment; filename=knowledge-artifact.pdf; filename*=UTF-8''{filename}"
        ),
    })


@router.get("/{artifact_id}/versions/{version_id}/export/docx")
async def export_artifact_docx(
    artifact_id: uuid.UUID,
    version_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(ArtifactVersion)
        .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
        .where(
            ArtifactVersion.id == version_id,
            ArtifactVersion.artifact_id == artifact_id,
            KnowledgeArtifact.owner_id == user.auth_user_id,
        )
    )
    version = result.scalar_one_or_none()
    if version is None:
        raise HTTPException(404, "Artifact version not found")
    try:
        content = KnowledgeArtifactContent.model_validate(version.content)
    except ValidationError:
        raise HTTPException(409, "Artifact version cannot be exported as Word") from None
    filename = quote(f"{content.title[:80]}-v{version.version_number}.docx", safe="")
    return Response(
        content=render_docx(build_document(content, str(version_id))),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Cache-Control": "private, no-store", "Content-Disposition": (
            f"attachment; filename=knowledge-artifact.docx; filename*=UTF-8''{filename}"
        )},
    )


@router.get("/{artifact_id}/versions/{version_id}/export/markdown")
async def export_artifact_markdown(
    artifact_id: uuid.UUID,
    version_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(ArtifactVersion)
        .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
        .where(
            ArtifactVersion.id == version_id,
            ArtifactVersion.artifact_id == artifact_id,
            KnowledgeArtifact.owner_id == user.auth_user_id,
        )
    )
    version = result.scalar_one_or_none()
    if version is None:
        raise HTTPException(404, "Artifact version not found")
    try:
        content = KnowledgeArtifactContent.model_validate(version.content)
    except ValidationError:
        raise HTTPException(409, "Artifact version cannot be exported as Markdown") from None
    filename = f"{content.title[:80]}-v{version.version_number}.md"
    return Response(
        content=render_markdown(content),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": (
                f'attachment; filename="knowledge-artifact-v{version.version_number}.md"; '
                f"filename*=UTF-8''{quote(filename, safe='')}"
            ),
        },
    )
