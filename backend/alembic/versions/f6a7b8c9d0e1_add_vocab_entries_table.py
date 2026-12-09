"""add vocab_entries table (personal vocabulary). Additive only: no existing table is changed.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-09 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vocab_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("lemma", sa.String(80), nullable=False),
        sa.Column("pos", sa.String(10), nullable=True),
        sa.Column("zh", sa.String(120), nullable=True),
        sa.Column("cefr", sa.String(4), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="known"),
        sa.Column("book_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("books.id", ondelete="SET NULL"), nullable=True),
        sa.Column("example", sa.String(600), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id", "lemma", name="uq_vocab_user_lemma"),
    )


def downgrade() -> None:
    op.drop_table("vocab_entries")
