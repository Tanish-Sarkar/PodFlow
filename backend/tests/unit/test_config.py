from podflow.core.config import AlembicSettings, Settings


def test_admin_database_setting_is_migration_only():
    runtime_url = "postgresql+psycopg://podflow_app@localhost:5432/podflow"
    admin_url = "postgresql+psycopg://migration_user@localhost:5432/podflow"

    application_settings = Settings(DATABASE_URL=runtime_url, ALEMBIC_DATABASE_URL=admin_url)
    migration_settings = AlembicSettings(ALEMBIC_DATABASE_URL=admin_url)

    assert "admin_database_url" not in Settings.model_fields
    assert application_settings.database_dsn == runtime_url
    assert migration_settings.database_dsn == admin_url


def test_knowledge_provider_settings_keep_api_key_secret_and_model_configurable():
    settings = Settings(
        GROQ_API_KEY="local-secret",
        KNOWLEDGE_MODEL_ID="openai/gpt-oss-20b",
        KNOWLEDGE_GENERATION_TIMEOUT_SECONDS=40,
    )

    assert settings.groq_api_key is not None
    assert settings.groq_api_key.get_secret_value() == "local-secret"
    assert "local-secret" not in repr(settings.groq_api_key)
    assert settings.knowledge_model_id == "openai/gpt-oss-20b"
    assert settings.knowledge_generation_timeout_seconds == 40
