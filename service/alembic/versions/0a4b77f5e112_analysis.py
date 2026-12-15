"""Retain the source and decision snapshot with each run."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0a4b77f5e112"
down_revision = "78f8fed0fa95"


def upgrade():
    op.add_column("runs", sa.Column("analysis", JSONB(none_as_null=True)))


def downgrade():
    op.drop_column("runs", "analysis")
