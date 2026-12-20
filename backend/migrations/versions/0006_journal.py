"""Revision journal and dismissed duplicate pairs."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.create_table(
        "changes_log",
        sa.Column("revision", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("at", sa.Text, nullable=False),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("prior", sa.JSON, nullable=False),
        sa.Column("result", sa.JSON, nullable=False),
    )
    op.create_table(
        "changes_index",
        sa.Column(
            "revision",
            sa.Integer,
            sa.ForeignKey("changes_log.revision", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("record_id", sa.Text, primary_key=True),
    )
    op.create_index("ix_changes_record", "changes_index", ["record_id"])


def downgrade():
    op.drop_table("changes_index")
    op.drop_table("changes_log")
