"""Track review decisions for each transaction on a page."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.add_column(
        "document_chunks",
        sa.Column("decisions", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade():
    op.drop_column("document_chunks", "decisions")
