"""Current table definitions. Keep past migrations pinned to their own layout."""

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
)

from backend.migrations import layout_v1

# Copy rather than mutate the tables used by the original Alembic migration.
metadata = MetaData()
for old in layout_v1.metadata.sorted_tables:
    old.to_metadata(metadata)

records = metadata.tables["records"]
users = metadata.tables["users"]
sessions = metadata.tables["sessions"]
settings = metadata.tables["settings"]
categories = metadata.tables["categories"]
tags = metadata.tables["tags"]
record_tags = metadata.tables["record_tags"]
attachments = metadata.tables["attachments"]
conversations = metadata.tables["conversations"]
messages = metadata.tables["messages"]
embeddings = metadata.tables["embeddings"]
ai_tasks = metadata.tables["ai_tasks"]
chunks = metadata.tables["document_chunks"]
relations = metadata.tables["record_relations"]
records.append_column(Column("deleted_at", DateTime(timezone=True), index=True))
records.append_column(Column("flow", Text, nullable=False, server_default="expense"))

records.append_column(Column("booked", Boolean, server_default="1"))
records.append_column(Column("organized", Boolean, server_default="0"))
for scoped, default in ((records, "life"), (conversations, "all")):
    scoped.append_column(Column("area", Text, server_default=default))
    scoped.append_column(Column("sensitive", Boolean, server_default="0"))
records.append_column(Column("context", JSON, server_default="{}"))
records.append_column(Column("later", Date))
records.append_column(Column("part_of", Text))
queue_keys = Table(
    "queue_keys",
    metadata,
    Column("token", Text, primary_key=True),
    Column(
        "record_id",
        Text,
        ForeignKey("records.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)
attachments.append_column(Column("digest", Text))
chunks.append_column(Column("decisions", JSON, server_default="[]"))
chunks.append_column(Column("reviewed", Boolean, server_default="0"))
chunks.append_column(Column("engine", Text, server_default="原文"))
chunks.append_column(Column("corrected", Boolean, server_default="0"))
chunks.append_column(Column("warning", Text, server_default=""))
scans = Table(
    "file_scans",
    metadata,
    Column(
        "file_id",
        Text,
        ForeignKey("attachments.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("status", Text),
    Column("done", Integer),
    Column("total", Integer),
    Column("note", Text),
    Column("token", Text),
    Column("cloud", Boolean),
    Column("ignored", Boolean),
)

__all__ = [
    "ai_tasks",
    "attachments",
    "categories",
    "chunks",
    "conversations",
    "embeddings",
    "messages",
    "metadata",
    "record_tags",
    "records",
    "relations",
    "scans",
    "sessions",
    "settings",
    "tags",
    "users",
]
