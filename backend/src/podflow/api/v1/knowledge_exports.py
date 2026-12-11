"""Owner-scoped exports for immutable knowledge artifact versions."""

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from podflow.api.dependencies.auth import get_current_user
from podflow.knowledge.markdown_export import render_markdown
from podflow.persistence.db.models.knowledge import ArtifactVersion, KnowledgeArtifact
from podflow.persistence.db.models.user import UserProfile
from podflow.persistence.db.session import get_db
from podflow.schemas.knowledge_artifact import KnowledgeArtifactContent

router = APIRouter(prefix="/api/v1/artifacts", tags=["knowledge-exports"])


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
