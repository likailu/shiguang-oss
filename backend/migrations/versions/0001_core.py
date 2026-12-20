"""Initialize a single-owner workspace. No AI integrations."""

from alembic import op

from backend.migrations.layout_v1 import metadata, settings

revision = "0001"
down_revision = None


def upgrade():
    metadata.create_all(op.get_bind())
    op.execute(settings.insert().values(id=1, revision=0))


def downgrade():
    metadata.drop_all(op.get_bind())
