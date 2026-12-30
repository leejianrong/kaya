"""personal_access_token and device_authorization: workspace allow-list and personal flag

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-30

KAY-176 (ADR 0020). Additive. `workspace_allow IS NULL` means unrestricted and `allow_personal`
defaults to true, so every existing token and every in-flight authorization behaves exactly as it
did.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("personal_access_token", "device_authorization")


def upgrade() -> None:
    """Upgrade schema."""
    for table in TABLES:
        op.add_column(
            table, sa.Column("workspace_allow", postgresql.ARRAY(sa.Integer()), nullable=True)
        )
        op.add_column(
            table,
            sa.Column("allow_personal", sa.Boolean(), server_default=sa.true(), nullable=False),
        )


def downgrade() -> None:
    """Downgrade schema. A narrowed token becomes a full-access one: that widens access, so do not
    downgrade with narrowed tokens in the wild without revoking them first."""
    for table in TABLES:
        op.drop_column(table, "allow_personal")
        op.drop_column(table, "workspace_allow")
