import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from podflow.api.dependencies.auth import get_current_user
from podflow.persistence.db.session import get_db


def test_dashboard_list_endpoints_return_saved_records(client):
    owner_id = uuid.uuid4()
    resource_id = uuid.uuid4()
    artifact_id = uuid.uuid4()
    now = datetime.now(UTC)
    resource = SimpleNamespace(
        id=resource_id, owner_id=owner_id, kind="url", submitted_url="https://example.com/",
        title="Source", metadata_json={}, created_at=now, updated_at=now,
    )
    artifact = SimpleNamespace(id=artifact_id, title="Brief", lifecycle_status="active")

    class Result:
        def scalars(self):
            return iter([resource])

        def all(self):
            return [(artifact, None)]

    class Session:
        async def execute(self, statement):
            assert owner_id in statement.compile().params.values()
            return Result()

    async def get_test_db():
        yield Session()

    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        auth_user_id=owner_id
    )
    client.app.dependency_overrides[get_db] = get_test_db
    sources = client.get("/api/v1/resources?limit=100")
    artifacts = client.get("/api/v1/artifacts?limit=100")
    assert sources.status_code == 200
    assert sources.json()[0]["id"] == str(resource_id)
    assert artifacts.status_code == 200
    assert artifacts.json()[0]["id"] == str(artifact_id)
