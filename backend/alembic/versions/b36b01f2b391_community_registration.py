"""Short-lived Discord web registration sessions and restricted security records."""
from alembic import op
import sqlalchemy as sa
revision = 'b36b01f2b391'
down_revision = 'a36c01f2b390'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('community_registration_sessions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('streamer_id', sa.Integer(), sa.ForeignKey('streamers.id', ondelete='CASCADE'), nullable=False),
        sa.Column('guild_id', sa.String(32), nullable=False),
        sa.Column('discord_id', sa.String(32), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('stage', sa.String(20), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_community_reg_identity', 'community_registration_sessions', ['streamer_id','discord_id','created_at'])
    op.create_table('community_registration_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('streamer_id', sa.Integer(), sa.ForeignKey('streamers.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('event_type', sa.String(32), nullable=False),
        sa.Column('encrypted_ip', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_community_registration_events_created_at','community_registration_events',['created_at'])

def downgrade():
    op.drop_table('community_registration_events')
    op.drop_table('community_registration_sessions')
