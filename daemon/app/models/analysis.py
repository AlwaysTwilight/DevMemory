import uuid
from datetime import datetime
from sqlalchemy import String, Text, Float, Boolean, DateTime, func, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class CommitAnalysis(Base):
    __tablename__ = "commit_analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repo_path: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    author_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    author_name: Mapped[str] = mapped_column(String(255), nullable=False)
    commit_message: Mapped[str] = mapped_column(Text, nullable=False)
    branch: Mapped[str] = mapped_column(String(255), nullable=False)

    # AI analysis
    summary: Mapped[str | None] = mapped_column(Text)
    change_type: Mapped[str | None] = mapped_column(String(50))
    is_breaking: Mapped[bool] = mapped_column(Boolean, default=False)
    impact_score: Mapped[float] = mapped_column(Float, default=0.0)
    affected_areas: Mapped[str] = mapped_column(Text, default="[]")   # JSON stored as text
    migration_notes: Mapped[str | None] = mapped_column(Text)
    api_changes: Mapped[str] = mapped_column(Text, default="[]")
    tags: Mapped[str] = mapped_column(Text, default="[]")
    changed_files: Mapped[str] = mapped_column(Text, default="[]")
    change_events: Mapped[str] = mapped_column(Text, default="[]")

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SecurityFinding(Base):
    __tablename__ = "security_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repo_path: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)
    commit_sha: Mapped[str | None] = mapped_column(String(64), index=True)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    line_number: Mapped[int] = mapped_column(default=0)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)  # CRITICAL | HIGH | MEDIUM
    finding_type: Mapped[str] = mapped_column(String(100), nullable=False)
    preview: Mapped[str] = mapped_column(Text, nullable=False)       # redacted preview
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
