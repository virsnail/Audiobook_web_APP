"""Personal vocabulary: words a user has marked in the HearYoutube key-word panel.

One row per user and lemma. status "known" = 初步掌握 (the user tapped "I know it"); the player
then stops showing that word as a key word. Deleting the row shows it again.
"""
import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base

VOCAB_STATUSES = ("known",)  # room for more later (e.g. "learning"), additive only


class VocabEntry(Base):
    __tablename__ = "vocab_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    lemma = Column(String(80), nullable=False)
    pos = Column(String(10), nullable=True)
    zh = Column(String(120), nullable=True)
    cefr = Column(String(4), nullable=True)
    status = Column(String(20), nullable=False, default="known")
    # where the user met it (kept when the book is deleted: the word stays known)
    book_id = Column(UUID(as_uuid=True), ForeignKey("books.id", ondelete="SET NULL"), nullable=True)
    example = Column(String(600), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (UniqueConstraint("user_id", "lemma", name="uq_vocab_user_lemma"),)
