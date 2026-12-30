"""attachment: the uploaded file's display name

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-30

KAY-228. Additive and nullable: rows uploaded before this have no recorded name, and render with a
generic one.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("attachment", sa.Column("filename", sa.String(length=255), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("attachment", "filename")
