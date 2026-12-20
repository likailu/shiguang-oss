"""Durable per-file OCR state and human-corrected page text."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.add_column("attachments", sa.Column("digest", sa.Text()))
    op.create_index("ix_attachments_digest", "attachments", ["digest"])
    op.add_column(
        "document_chunks",
        sa.Column("engine", sa.Text(), nullable=False, server_default="原文"),
    )
    op.add_column(
        "document_chunks",
        sa.Column("corrected", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "document_chunks",
        sa.Column("warning", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "file_scans",
        sa.Column(
            "file_id",
            sa.Text(),
            sa.ForeignKey("attachments.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("done", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("token", sa.Text(), nullable=False, server_default=""),
        sa.Column("cloud", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ignored", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_file_scans_status", "file_scans", ["status"])


def downgrade():
    op.drop_table("file_scans")
    op.drop_index("ix_attachments_digest", table_name="attachments")
    op.drop_column("attachments", "digest")
    for col in ("warning", "corrected", "engine"):
        op.drop_column("document_chunks", col)
