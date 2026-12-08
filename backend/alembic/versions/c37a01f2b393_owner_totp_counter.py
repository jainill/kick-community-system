"""Persist last accepted owner authenticator time step."""
from alembic import op
import sqlalchemy as sa
revision = 'c37a01f2b393'
down_revision = 'b36b11f2b392'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('platform_accounts', sa.Column('last_totp_counter', sa.BigInteger(), nullable=True))

def downgrade():
    op.drop_column('platform_accounts', 'last_totp_counter')
