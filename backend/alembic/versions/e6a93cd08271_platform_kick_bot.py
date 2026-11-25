"""Platform-wide Kick chat bot OAuth identity.

Revision ID: e6a93cd08271
Revises: b4e1c6d9a207
"""
from alembic import op
import sqlalchemy as sa

revision = "e6a93cd08271"
down_revision = "b4e1c6d9a207"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_kick_bots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kick_user_id", sa.String(64), nullable=True),
        sa.Column("kick_username", sa.String(100), nullable=True),
        sa.Column("access_token_encrypted", sa.Text(), nullable=True),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scopes", sa.Text(), nullable=True),
        sa.Column("is_connected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "platform_kick_bot_oauth_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("platform_account_id", sa.Integer(), sa.ForeignKey("platform_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("verifier_encrypted", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("platform_kick_bot_oauth_states")
    op.drop_table("platform_kick_bots")
