"""Remove retired owner verification state and revoke all pre-change owner sessions."""
from alembic import op
import sqlalchemy as sa
revision = 'c37c01f2b395'
down_revision = 'c37b01f2b394'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text('UPDATE platform_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL'))
    with op.batch_alter_table('platform_accounts') as batch:
        for name in ('email_otp_attempts', 'email_otp_issued', 'email_otp_digest', 'email_otp_challenge', 'last_totp_counter'):
            batch.drop_column(name)


def downgrade():
    with op.batch_alter_table('platform_accounts') as batch:
        batch.add_column(sa.Column('last_totp_counter', sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column('email_otp_challenge', sa.String(64), nullable=True))
        batch.add_column(sa.Column('email_otp_digest', sa.String(64), nullable=True))
        batch.add_column(sa.Column('email_otp_issued', sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column('email_otp_attempts', sa.Integer(), nullable=False, server_default='0'))
    # Never resurrect revoked sessions or consumed authentication challenges.
