from urllib.parse import urlsplit

import pytest
from nimbus_api.config import database_url
from psycopg.conninfo import conninfo_to_dict


def test_database_url_percent_encodes_each_connection_component() -> None:
    url = database_url(
        {
            "POSTGRES_USER": "nimbus@local",
            "POSTGRES_PASSWORD": "p@ss:/?#%",
            "POSTGRES_DB": "nimbus/project",
            "POSTGRES_HOST": "db.internal",
            "POSTGRES_PORT": "6543",
        }
    )

    parsed = urlsplit(url)
    connection_parts = conninfo_to_dict(url)

    assert parsed.scheme == "postgresql"
    assert parsed.hostname == "db.internal"
    assert parsed.port == 6543
    assert connection_parts["user"] == "nimbus@local"
    assert connection_parts["password"] == "p@ss:/?#%"
    assert connection_parts["dbname"] == "nimbus/project"


def test_database_url_normalizes_the_sqlalchemy_driver_prefix() -> None:
    assert database_url({"DATABASE_URL": "postgresql+psycopg://u:p@localhost/db"}) == (
        "postgresql://u:p@localhost/db"
    )


def test_postgres_components_are_canonical_over_a_stale_url() -> None:
    url = database_url(
        {
            "DATABASE_URL": "postgresql://old:stale@localhost/old",
            "POSTGRES_USER": "nimbus",
            "POSTGRES_PASSWORD": "new@password",
            "POSTGRES_DB": "nimbus",
        }
    )

    assert url == "postgresql://nimbus:new%40password@localhost:5432/nimbus"


def test_database_url_reports_missing_component_settings() -> None:
    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD"):
        database_url({"POSTGRES_USER": "nimbus", "POSTGRES_DB": "nimbus"})


def test_openai_key_used_only_for_explicit_official_base_url(monkeypatch):
    from nimbus_api.llm import ChatLLM

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.openai.com/v1/")
    assert ChatLLM.from_env().api_key == "test-key"
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    assert ChatLLM.from_env().api_key == ""
