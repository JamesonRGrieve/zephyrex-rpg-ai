"""endpoint extra headers

Revision ID: a9c1e3b5d7f2
Revises: e3f5a7b9c1d4
Create Date: 2026-12-07 14:00:00.000000

An endpoint's own request headers (SillyTavern's custom headers): ModelEndpointModel.extra_headers, sent with every
request to it, never over the app's own (Self Hosted AI, 2026-12-07: bifrost drops extra fields such as
stop_token_ids unless the request says x-bf-passthrough-extra-params: true). Existing rows are {}.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a9c1e3b5d7f2"
down_revision: str | None = "e3f5a7b9c1d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("model_endpoints", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "extra_headers",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
                comment="Extra request headers, sent with each request to it",
            )
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("model_endpoints", schema=None) as batch_op:
        batch_op.drop_column("extra_headers")
