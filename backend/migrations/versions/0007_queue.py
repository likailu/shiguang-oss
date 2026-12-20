"""Accounting choices and disposable local review index."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    for name, default in [("booked", sa.true()), ("organized", sa.false())]:
        op.add_column(
            "records",
            sa.Column(name, sa.Boolean, server_default=default, nullable=False),
        )
    op.add_column("records", sa.Column("later", sa.Date))
    op.add_column("records", sa.Column("part_of", sa.Text))
    op.create_table(
        "queue_keys",
        sa.Column("token", sa.Text, primary_key=True),
        sa.Column(
            "record_id",
            sa.Text,
            sa.ForeignKey("records.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_queue_by_record", "queue_keys", ["record_id"])
    op.create_index("ix_file_digest", "attachments", ["digest"])
    op.create_index(
        "ix_queue_state", "records", ["deleted_at", "source", "flow", "later"]
    )


def downgrade():
    op.drop_index("ix_queue_state", table_name="records")
    op.drop_index("ix_file_digest", table_name="attachments")
    op.drop_table("queue_keys")
    for k in ("part_of", "later", "organized", "booked"):
        op.drop_column("records", k)
