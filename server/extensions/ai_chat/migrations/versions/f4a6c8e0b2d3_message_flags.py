"""message flags

Revision ID: f4a6c8e0b2d3
Revises: a9c1e3b5d7f2
Create Date: 2026-12-13 12:00:00.000000

What the checks found in a model's line, kept beside it as written (the operator, 2026-12-13: nothing a model writes is
dropped, cut or rewritten on its own; contract output_flags): ChatMessageModel.flags, [{kind, note, spans}], null until a
check finds something.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4a6c8e0b2d3"
down_revision: str | None = "a9c1e3b5d7f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("chat_messages", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "flags",
                sa.JSON(),
                nullable=True,
                comment="What the checks found in a model's line, kept as written: [{kind, note, spans}] (output_flags)",
            )
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("chat_messages", schema=None) as batch_op:
        batch_op.drop_column("flags")
