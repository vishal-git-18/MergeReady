"""Database engine and session factory."""

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from mergeready.config import Settings, load_settings


def database_url(settings: Settings) -> URL:
    # URL.create handles special characters in the password safely.
    return URL.create(
        "mysql+pymysql",
        username=settings.mysql_user,
        password=settings.mysql_password,
        host=settings.mysql_host,
        port=settings.mysql_port,
        database=settings.mysql_database,
        query={"charset": "utf8mb4"},
    )


def make_engine(settings: Settings | None = None) -> Engine:
    settings = settings or load_settings()
    return create_engine(database_url(settings), pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
