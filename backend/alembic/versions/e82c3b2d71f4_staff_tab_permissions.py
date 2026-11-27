"""Add staff-specific dashboard tabs and consolidate legacy admin accounts.

Revision ID: e82c3b2d71f4
Revises: e6a93cd08271
"""
from alembic import op
import sqlalchemy as sa

revision = "e82c3b2d71f4"
down_revision = "e6a93cd08271"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dashboard_accounts", sa.Column("tab_permissions", sa.JSON(), nullable=True))
    # Existing admins retain their tab visibility. Sensitive operations are
    # still separately controlled by their route-level security guards.
    op.execute("""
        UPDATE dashboard_accounts
        SET tab_permissions = '["overview","community","giveaways","points-shop","slot-queue","bonus-hunts","tournaments","commands","settings","audit-logs"]'::json,
            role = 'moderator'
        WHERE role = 'admin'
    """)


def downgrade():
    # Deliberately do not guess which moderators were previously admins.
    op.drop_column("dashboard_accounts", "tab_permissions")
