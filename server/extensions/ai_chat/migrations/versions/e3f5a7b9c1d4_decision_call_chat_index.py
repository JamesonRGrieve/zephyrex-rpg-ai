"""decision call chat index

Revision ID: e3f5a7b9c1d4
Revises: d7e9f1a3b5c8
Create Date: 2026-11-30 18:30:00.000000

Zephyrex RPG, 2026-11-30 (the operator: "This chat could not be loaded. NetworkError"): every open chat polls
processing every 1.5 s while busy, and each poll read the chat's decision calls by a sequential scan of the
whole table (1.1 billion rows read on dev). The chat's running calls are found by this index instead.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e3f5a7b9c1d4"
down_revision: str | None = "d7e9f1a3b5c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX = "ix_decision_calls_chat_id_status"


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(INDEX, "decision_calls", ["chat_id", "status"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(INDEX, table_name="decision_calls")
