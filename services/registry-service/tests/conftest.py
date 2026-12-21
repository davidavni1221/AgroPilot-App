import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

import database
from config import Settings
from main import app
from seed_postgres import seed
from tables import metadata

SERVICE_DIR = Path(__file__).resolve().parent.parent
SEED_SCRIPT = SERVICE_DIR / "seed_registry.sh"


def require_test_database_url() -> str:
    """Returns TEST_DATABASE_URL, skips if unset, fails unless it names registry_test (seeding drops tables)."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    if urlsplit(url).path != "/registry_test":
        pytest.fail("TEST_DATABASE_URL must point to the registry_test database (seeding drops tables)")
    return url


@pytest.fixture(autouse=True)
def ignore_env_file(monkeypatch):
    """A developer's .env (DATABASE_URL for the real database) must never reach the tests."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)


@pytest.fixture(autouse=True)
def fake_aws(monkeypatch):
    """Every test runs against moto's in-memory AWS, never the real bucket, even with ~/.aws/credentials on a laptop."""
    for name in [n for n in os.environ if n.startswith("AWS_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", os.devnull)
    monkeypatch.setenv("AWS_CONFIG_FILE", os.devnull)
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    with mock_aws():
        yield


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """בונה מסד חדש מ-seed לכל בדיקה, כך שהבדיקות לא משנות את registry.db האמיתי."""
    path = tmp_path / "registry.db"
    subprocess.run(["bash", str(SEED_SCRIPT), str(path)], check=True, cwd=SERVICE_DIR, capture_output=True)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(database, "DB_PATH", path)
    return path


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, monkeypatch):
    if request.param == "sqlite":
        request.getfixturevalue("db_path")
    else:
        url = require_test_database_url()
        monkeypatch.setenv("DATABASE_URL", url)
        seed(url)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(params=["sqlite", "postgres"])
def session(request, monkeypatch):
    """A connection to a fresh database with every table and no rows, for tests that skip HTTP."""
    if request.param == "sqlite":
        # Built by seed_registry.sh and emptied: the real SQLite schema, with UNIQUE (farm_id, name), which tables.py lacks.
        request.getfixturevalue("db_path")
        with database.engine().begin() as connection:
            for table in reversed(metadata.sorted_tables):
                connection.execute(table.delete())
    else:
        monkeypatch.setenv("DATABASE_URL", require_test_database_url())
        metadata.drop_all(database.engine())
        metadata.create_all(database.engine())
    with database.engine().connect() as connection:
        yield connection
    if request.param == "postgres":
        metadata.drop_all(database.engine())
