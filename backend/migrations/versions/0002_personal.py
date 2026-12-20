"""Finance direction and reversible deletion."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column("records", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.add_column(
        "records",
        sa.Column("flow", sa.Text(), nullable=False, server_default="expense"),
    )
    op.create_index("ix_records_deleted_at", "records", ["deleted_at"])
    op.create_index("ix_records_scope", "records", ["deleted_at", "source", "date"])


def downgrade():
    op.drop_index("ix_records_scope", table_name="records")
    op.drop_index("ix_records_deleted_at", table_name="records")
    op.drop_column("records", "flow")
    op.drop_column("records", "deleted_at")
