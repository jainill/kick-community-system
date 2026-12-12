"""Add bounded, disclosed registration metadata without changing existing records."""
from alembic import op
import sqlalchemy as sa
revision = 'd42a01f2b399'
down_revision = 'd41a01f2b398'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('community_registration_sessions', sa.Column('pending_metadata', sa.JSON(), nullable=True))
    op.add_column('community_registration_events', sa.Column('security_metadata', sa.JSON(), nullable=True))

def downgrade():
    op.drop_column('community_registration_events', 'security_metadata')
    op.drop_column('community_registration_sessions', 'pending_metadata')
