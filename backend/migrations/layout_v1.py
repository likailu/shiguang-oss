"""Version 1 database layout. Keep the initial migration independent of future models."""

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy import Column as C
from sqlalchemy import ForeignKey as FK
from sqlalchemy.dialects.postgresql import JSONB

# Preserve the PostgreSQL layout and use the corresponding SQLite storage types.
json_value = JSON().with_variant(JSONB(), "postgresql")
identity_type = BigInteger().with_variant(Integer(), "sqlite")
metadata = MetaData()
users = Table(
    "users",
    metadata,
    C("id", Integer, primary_key=True, autoincrement=False),
    C("password_hash", Text, nullable=False),
    C("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("id=1", name="one_owner"),
)
sessions = Table(
    "sessions",
    metadata,
    C("digest", Text, primary_key=True),
    C("owner", Integer, FK("users.id", ondelete="CASCADE"), nullable=False),
    C("expires", DateTime(timezone=True), index=True, nullable=False),
)
settings = Table(
    "settings",
    metadata,
    C("id", Integer, primary_key=True, autoincrement=False),
    C("revision", BigInteger, nullable=False),
    C("prefs", json_value),
    CheckConstraint("id=1", name="single_space"),
)
categories = Table(
    "categories",
    metadata,
    C("id", Text, primary_key=True),
    C("name", Text, nullable=False),
    C("icon", Text, nullable=False),
    C("color", Text, nullable=False),
    C("dark", Text, nullable=False),
    C("fields", json_value, nullable=False),
    C("position", Integer, nullable=False),
    UniqueConstraint("name", deferrable=True, initially="DEFERRED").ddl_if(
        dialect="postgresql"
    ),
    UniqueConstraint("name").ddl_if(dialect="sqlite"),
)
tags = Table(
    "tags",
    metadata,
    C("name", Text, primary_key=True),
    C("position", Integer, nullable=False),
)
records = Table(
    "records",
    metadata,
    C("id", Text, primary_key=True),
    C(
        "category_id",
        Text,
        FK("categories.id", deferrable=True, initially="DEFERRED"),
        index=True,
        nullable=False,
    ),
    C("title", Text, nullable=False),
    C("text", Text, nullable=False),
    C("date", Date, nullable=False),
    C("time", Time, nullable=False),
    C("created_at", DateTime(timezone=True), nullable=False),
    C("updated_at", DateTime(timezone=True), nullable=False),
    C("cost", Numeric(16, 2)),
    C("km", Numeric(16, 2)),
    C("metadata", json_value, nullable=False),
    C("favorite", Boolean, nullable=False),
    C("source", Text, nullable=False),
    C("icon", Text),
    CheckConstraint("cost>=0 AND km>=0"),
)
Index("idx_record_date", records.c.date, records.c.time, records.c.created_at)
record_tags = Table(
    "record_tags",
    metadata,
    C("record_id", Text, FK("records.id", ondelete="CASCADE"), primary_key=True),
    C(
        "tag",
        Text,
        FK("tags.name", deferrable=True, initially="DEFERRED"),
        primary_key=True,
        index=True,
    ),
    C("position", Integer, nullable=False),
)
attachments = Table(
    "attachments",
    metadata,
    C("id", Text, primary_key=True),
    C(
        "record_id",
        Text,
        FK("records.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    ),
    C("name", Text, nullable=False),
    C("type", Text, nullable=False),
    C("size", Integer, nullable=False),
    C("object_key", Text, unique=True, nullable=False),
    C("position", Integer, nullable=False),
)
conversations = Table(
    "conversations",
    metadata,
    C("id", Text, primary_key=True),
    C("sample", Boolean, nullable=False),
    C("position", Integer, nullable=False),
)
messages = Table(
    "messages",
    metadata,
    C(
        "conversation_id",
        Text,
        FK("conversations.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    C("position", Integer, primary_key=True),
    C("role", Text, nullable=False),
    C("content", Text, nullable=False),
    C("at", DateTime(timezone=True), nullable=False),
)
relations = Table(
    "record_relations",
    metadata,
    C("source_id", Text, FK("records.id", ondelete="CASCADE"), primary_key=True),
    C("target_id", Text, FK("records.id", ondelete="CASCADE"), primary_key=True),
    C("kind", Text, primary_key=True),
)
chunks = Table(
    "document_chunks",
    metadata,
    C("id", identity_type, Identity(), primary_key=True),
    C("attachment_id", Text, FK("attachments.id", ondelete="CASCADE"), nullable=False),
    C("position", Integer, nullable=False),
    C("text", Text, nullable=False),
)
embeddings = Table(
    "embeddings",
    metadata,
    C(
        "chunk_id",
        BigInteger,
        FK("document_chunks.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    C("model", Text, primary_key=True),
    C("dimensions", Integer, nullable=False),
)
ai_tasks = Table(
    "ai_tasks",
    metadata,
    C("id", identity_type, Identity(), primary_key=True),
    C("record_id", Text, FK("records.id", ondelete="CASCADE"), nullable=False),
    C("status", Text, nullable=False),
    C("kind", Text, nullable=False),
)
