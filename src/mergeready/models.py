"""Database tables, defined as Python classes (SQLAlchemy ORM)."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Allowed values for runs.status
RUN_QUEUED = "queued"
RUN_RUNNING = "running"
RUN_SUCCEEDED = "succeeded"
RUN_FAILED = "failed"
RUN_CANCELLED = "cancelled"


class Base(DeclarativeBase):
    """All models inherit from this. Alembic reads Base.metadata to see our tables."""


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class Repo(TimestampMixin, Base):
    __tablename__ = "repos"

    id: Mapped[int] = mapped_column(primary_key=True)
    github_id: Mapped[int] = mapped_column(BigInteger, unique=True)  # GitHub's own repo id
    owner: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(100))
    full_name: Mapped[str] = mapped_column(String(200), unique=True)  # "owner/name"


class PullRequest(TimestampMixin, Base):
    __tablename__ = "pull_requests"
    __table_args__ = (UniqueConstraint("repo_id", "number", name="uq_pr_repo_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    repo_id: Mapped[int] = mapped_column(ForeignKey("repos.id"))
    number: Mapped[int]  # the PR number shown on GitHub (#42)
    title: Mapped[str] = mapped_column(String(500))
    author: Mapped[str] = mapped_column(String(100))
    base_ref: Mapped[str] = mapped_column(String(255))  # branch being merged into
    head_ref: Mapped[str] = mapped_column(String(255))  # branch with the changes
    head_sha: Mapped[str] = mapped_column(String(40))  # latest commit on the head branch
    state: Mapped[str] = mapped_column(String(10))  # "open" or "closed"
    draft: Mapped[bool] = mapped_column(Boolean, default=False)


class Run(TimestampMixin, Base):
    """One review of one PR at one specific commit."""

    __tablename__ = "runs"
    # Same PR + same commit can only have one run. This is what makes polling idempotent.
    __table_args__ = (
        UniqueConstraint("repo_id", "pr_number", "head_sha", name="uq_run_repo_pr_sha"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    repo_id: Mapped[int] = mapped_column(ForeignKey("repos.id"))
    pr_number: Mapped[int]
    head_sha: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default=RUN_QUEUED)
