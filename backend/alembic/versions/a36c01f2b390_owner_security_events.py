"""Restricted dashboard login security records."""
from alembic import op
import sqlalchemy as sa
revision = "a36c01f2b390"
down_revision = "f24b7d0136a2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("owner_security_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("streamer_id", sa.Integer()),
        sa.Column("account_id", sa.Integer()),
        sa.Column("successful", sa.Boolean(), nullable=False),
        sa.Column("encrypted_ip", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_owner_security_events_created_at", "owner_security_events", ["created_at"])


def downgrade():
    op.drop_index("ix_owner_security_events_created_at", table_name="owner_security_events")
    op.drop_table("owner_security_events")
