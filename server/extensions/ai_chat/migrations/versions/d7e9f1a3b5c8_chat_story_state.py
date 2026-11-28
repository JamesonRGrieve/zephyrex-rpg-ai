"""chat story state

Revision ID: d7e9f1a3b5c8
Revises: c9d1e3f5a7b2
Create Date: 2026-11-28 03:30:00.000000

What the story checks keep on a chat (the operator, 2026-11-28: decision-model questions that keep the story's
structure, sanity, cohesion and flow): ChatModel.story_state, the scenario's clues revealed so far. Existing rows start
empty.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7e9f1a3b5c8"
down_revision: str | None = "c9d1e3f5a7b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("chats", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "story_state",
                sa.JSON(),
                nullable=False,
                server_default="{}",
                comment="What the story checks keep: the scenario's clues revealed so far",
            )
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("chats", schema=None) as batch_op:
        batch_op.drop_column("story_state")
