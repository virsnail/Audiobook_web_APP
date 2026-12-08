"""HearYoutube job table: one row per YouTube video being prepared by the home worker."""
import uuid
from datetime import datetime

from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class HytJob(Base):
    __tablename__ = "hyt_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The Book row (book_type="hyt") that the job fills; deleting the book deletes the job.
    book_id = Column(UUID(as_uuid=True), ForeignKey("books.id", ondelete="CASCADE"),
                     nullable=False, unique=True, index=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    url = Column(String(500), nullable=False)
    video_id = Column(String(20), nullable=False, unique=True, index=True)
    # queued -> processing -> done | failed   (see docs/contracts.md K-01)
    status = Column(String(20), nullable=False, default="queued", index=True)
    stage = Column(String(30), nullable=True)
    message = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    not_before = Column(DateTime, nullable=True)  # retry back-off
    heartbeat_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
