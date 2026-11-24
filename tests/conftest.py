"""Shared fixtures. Database tests use a SEPARATE database, `mergeready_test`, never your dev data."""

import pytest
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from fake_github import FakeAuth, FakeGitHub
from mergeready.config import load_settings
from mergeready.db import database_url, make_session_factory
from mergeready.models import Base, PullRequest, Repo, Run

TEST_DB = "mergeready_test"

SETUP_HINT = (
    "Test database unavailable. Start MySQL (`docker compose up -d`) and, once, grant access:\n"
    "  \"GRANT ALL ON mergeready_test.* TO 'mergeready_admin'@'%';\" | "
    "docker exec -i mergeready-mysql sh -c 'MYSQL_PWD=$MYSQL_ROOT_PASSWORD mysql -uroot'"
)


@pytest.fixture(scope="session")
def test_engine():
    settings = load_settings().model_copy(update={"mysql_database": TEST_DB})
    assert settings.mysql_database.endswith("_test")  # safety: never wipe a real database

    # Connect with no database selected, so we can create the test one if needed.
    server_url = URL.create(
        "mysql+pymysql", username=settings.mysql_user, password=settings.mysql_password,
        host=settings.mysql_host, port=settings.mysql_port,
    )
    try:
        with create_engine(server_url).begin() as conn:
            conn.execute(text(f"CREATE DATABASE IF NOT EXISTS {TEST_DB} CHARACTER SET utf8mb4"))
    except OperationalError as e:
        if e.orig.args[0] == 2003:  # "can't connect": MySQL simply is not running
            pytest.skip("MySQL is not running (`docker compose up -d`); database tests skipped")
        # Anything else (no permission, bad password...) is a setup problem: fail loudly.
        pytest.fail(f"{SETUP_HINT}\n\nUnderlying error: {e.orig}", pytrace=False)

    engine = create_engine(database_url(settings))
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(test_engine) -> sessionmaker:
    """A session factory on an empty test database (cleared before every test)."""
    assert test_engine.url.database.endswith("_test")
    with test_engine.begin() as conn:
        for model in (Run, PullRequest, Repo):  # children first (foreign keys)
            conn.execute(model.__table__.delete())
    return make_session_factory(test_engine)


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def auth() -> FakeAuth:
    return FakeAuth()
