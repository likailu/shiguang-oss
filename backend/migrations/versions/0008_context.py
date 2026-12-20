"""App-level protected records, areas and portable dossier references."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    for table in ("records", "conversations"):
        op.add_column(
            table,
            sa.Column(
                "area",
                sa.Text,
                nullable=False,
                server_default="life" if table == "records" else "all",
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "sensitive", sa.Boolean, nullable=False, server_default=sa.false()
            ),
        )
        op.create_index("ix_access_" + table, table, ["sensitive", "area"])
    op.add_column(
        "records", sa.Column("context", sa.JSON, nullable=False, server_default="{}")
    )


def downgrade():
    op.drop_column("records", "context")
    for table in ("records", "conversations"):
        op.drop_index("ix_access_" + table, table_name=table)
        op.drop_column(table, "area")
        op.drop_column(table, "sensitive")
