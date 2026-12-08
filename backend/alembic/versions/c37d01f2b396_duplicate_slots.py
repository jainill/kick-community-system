"""Add opt-in duplicate active-slot prevention."""
from alembic import op
import sqlalchemy as sa
revision = 'c37d01f2b396'
down_revision = 'c37c01f2b395'
branch_labels = None
depends_on = None
def upgrade():
    op.add_column('streamer_chat_settings', sa.Column('prevent_duplicate_slots', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table('owner_alert_dispatches', sa.Column('window_start', sa.DateTime(timezone=True), primary_key=True), sa.Column('status', sa.String(20), nullable=False))
def downgrade():
    op.drop_table('owner_alert_dispatches')
    op.drop_column('streamer_chat_settings', 'prevent_duplicate_slots')
