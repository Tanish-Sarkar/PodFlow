import uuid

from podflow.chat.evidence import project_artifact
from podflow.schemas.knowledge_artifact import KnowledgeArtifactContent


def test_projection_carries_pinned_version_and_source_provenance():
    artifact_version_id = uuid.uuid4()
    source_version_id = uuid.uuid4()
    content = KnowledgeArtifactContent.model_validate({
        "schema_version": "1.0",
        "title": "Operating systems",
        "summary": "A concise summary.",
        "evidence_assessment": "sufficient",
        "sections": [],
        "key_findings": [{
            "text": "A process has its own address space.",
            "references": [{
                "passage_id": "p-1",
                "resource_id": str(uuid.uuid4()),
                "resource_version_id": str(source_version_id),
                "source_title": "Process model",
                "source_url": "https://example.test/process",
                "excerpt": "Each process has a private address space.",
                "locators": [{"kind": "page", "page": 4}],
            }],
        }],
        "relationships": [],
        "open_questions": [],
        "limitations": [],
        "sources": [],
    })

    [clip] = project_artifact(content, str(artifact_version_id))

    assert clip.id == f"{artifact_version_id}:0"
    assert clip.text == "A process has its own address space."
    assert clip.citations[0].artifact_version_id == str(artifact_version_id)
    assert clip.citations[0].source_version_id == str(source_version_id)
    assert clip.citations[0].source_title == "Process model"
    assert clip.citations[0].excerpt == "Each process has a private address space."
    assert clip.citations[0].locators == ({"kind": "page", "page": 4},)


def test_projection_discards_blocks_citing_browser_checks():
    content = KnowledgeArtifactContent.model_validate({
        "schema_version": "1.0", "title": "Study", "summary": "Summary.",
        "evidence_assessment": "sufficient", "sections": [],
        "key_findings": [{"text": "This concerns browser verification.", "references": [{
            "passage_id": "p-1", "resource_id": str(uuid.uuid4()),
            "resource_version_id": str(uuid.uuid4()), "source_title": "Study",
            "source_url": "https://example.test/",
            "excerpt": "A quick browser check, then you're on your way. "
                       "This is a measure against bots and malicious requests. "
                       "Your browser is given a calculation task.",
            "locators": [],
        }]}],
        "relationships": [], "open_questions": [], "limitations": [], "sources": [],
    })
    assert project_artifact(content, str(uuid.uuid4())) == ()
