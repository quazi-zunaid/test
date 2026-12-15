"""Keep immutable SKU series off the hot list and progress paths."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "ab38ec0d75fe"
down_revision = "2fae18cb501a"


def upgrade():
    op.add_column("recommendations", sa.Column("snapshot", JSONB))


def downgrade():
    op.drop_column("recommendations", "snapshot")
