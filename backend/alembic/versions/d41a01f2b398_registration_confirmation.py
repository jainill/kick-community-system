"""Pending bot confirmation and optional first-party registration indicators."""
from alembic import op
import sqlalchemy as sa
revision = 'd41a01f2b398'
down_revision = 'c37d21f2b397'
branch_labels = None
depends_on = None

SESSION = [('confirmation_hash',sa.String(64)),('pending_kick',sa.String(100)),('pending_rainbet',sa.String(100)),('pending_ip',sa.Text()),('pending_network',sa.String(20)),('pending_browser',sa.String(64)),('pending_device',sa.String(24)),('pending_network_match',sa.String(64))]
EVENT = [('browser_match',sa.String(64)),('device_category',sa.String(24)),('network_match',sa.String(64))]
def upgrade():
    for name,typ in SESSION: op.add_column('community_registration_sessions',sa.Column(name,typ,nullable=True))
    op.create_index('ux_registration_confirmation_hash','community_registration_sessions',['confirmation_hash'],unique=True)
    for name,typ in EVENT: op.add_column('community_registration_events',sa.Column(name,typ,nullable=True))
    op.create_index('ix_reg_browser_match','community_registration_events',['streamer_id','browser_match','created_at'])
    op.create_index('ix_reg_network_match','community_registration_events',['streamer_id','network_match','created_at'])
def downgrade():
    op.drop_index('ix_reg_browser_match',table_name='community_registration_events')
    op.drop_index('ix_reg_network_match',table_name='community_registration_events')
    for name,_ in EVENT: op.drop_column('community_registration_events',name)
    op.drop_index('ux_registration_confirmation_hash',table_name='community_registration_sessions')
    for name,_ in SESSION: op.drop_column('community_registration_sessions',name)
