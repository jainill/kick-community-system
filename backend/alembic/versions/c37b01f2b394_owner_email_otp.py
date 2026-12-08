"""Persist one owner email challenge per account."""
from alembic import op
import sqlalchemy as sa
revision = 'c37b01f2b394'
down_revision = 'c37a01f2b393'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('platform_accounts', sa.Column('email_otp_challenge', sa.String(64), nullable=True))
    op.add_column('platform_accounts', sa.Column('email_otp_digest', sa.String(64), nullable=True))
    op.add_column('platform_accounts', sa.Column('email_otp_issued', sa.BigInteger(), nullable=True))
    op.add_column('platform_accounts', sa.Column('email_otp_attempts', sa.Integer(), nullable=False, server_default='0'))

def downgrade():
    for name in ('email_otp_attempts', 'email_otp_issued', 'email_otp_digest', 'email_otp_challenge'):
        op.drop_column('platform_accounts', name)
