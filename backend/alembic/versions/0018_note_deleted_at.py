"""note.deleted_at: the notes trash

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-25

KAY-139 (ADR 0015 precondition 2). A nullable timestamp: `NULL` is a live note, which is every note
that exists, so nothing changes for anyone. A partial index serves the trash list, which is the only
query that looks for the non-null rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("note", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_note_deleted_at",
        "note",
        ["deleted_at"],
        postgresql_where=sa.text("deleted_at IS NOT NULL"),
    )


def downgrade() -> None:
    """Downgrade schema. Trashed notes become live again: nothing is lost."""
    op.drop_index(
        "ix_note_deleted_at", table_name="note", postgresql_where=sa.text("deleted_at IS NOT NULL")
    )
    op.drop_column("note", "deleted_at")
