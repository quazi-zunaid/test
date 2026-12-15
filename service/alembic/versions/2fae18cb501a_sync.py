"""Tenant sync checkpoints and job metrics."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "2fae18cb501a"
down_revision = "92d24c80af71"


def upgrade():
    op.add_column("sync_jobs", sa.Column("metrics", JSONB))
    op.add_column("client_integrations", sa.Column("checkpoint", JSONB))
    op.execute("""UPDATE client_integrations SET config=config || '{"_replay": true}'::jsonb
        WHERE client_id='demo-commerce' AND adapter_type='synthetic' AND config_revision=1
        AND config='{"historyYears": 3,"productCount": 1}'::jsonb""")


def downgrade():
    op.execute(
        "UPDATE client_integrations SET config=config-'_replay' WHERE config ? '_replay'"
    )
    op.drop_column("client_integrations", "checkpoint")
    op.drop_column("sync_jobs", "metrics")
