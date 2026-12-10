import config


def _clear(monkeypatch):
    for name in config._DB_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_sqlite_when_no_database_env(monkeypatch):
    _clear(monkeypatch)
    assert config._database_url().startswith("sqlite:///")


def test_database_url_has_priority_and_driver_prefix(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", "postgres://u:p@pooler.example:6543/postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://a:b@host:6543/db")
    assert config._database_url() == "postgresql+psycopg://a:b@host:6543/db"


def test_vercel_supabase_integration_url_is_cleaned(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", "postgres://u:p@pooler.example:6543/postgres?sslmode=require&supa=base-pooler.x")
    url = config._database_url()
    assert url == "postgresql+psycopg://u:p@pooler.example:6543/postgres?sslmode=require"
    assert "supa" not in url
