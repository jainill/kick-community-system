
"""add separate platform and dashboard accounts

Revision ID: c34606349836
Revises: d337d274b36b
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c34606349836"
down_revision: Union[str, Sequence[str], None] = "d337d274b36b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create platform owner accounts.
    op.create_table(
        "platform_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_platform_accounts_id",
        "platform_accounts",
        ["id"],
    )
    op.create_index(
        "ix_platform_accounts_username",
        "platform_accounts",
        ["username"],
        unique=True,
    )

    # Create streamer dashboard accounts.
    op.create_table(
        "dashboard_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("streamer_id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_by_dashboard_account_id",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by_dashboard_account_id"],
            ["dashboard_accounts.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["streamer_id"],
            ["streamers.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "streamer_id",
            "username",
            name="uq_dashboard_accounts_streamer_username",
        ),
    )
    op.create_index(
        "ix_dashboard_accounts_id",
        "dashboard_accounts",
        ["id"],
    )
    op.create_index(
        "ix_dashboard_accounts_streamer_id",
        "dashboard_accounts",
        ["streamer_id"],
    )
    op.create_index(
        "ix_dashboard_accounts_username",
        "dashboard_accounts",
        ["username"],
    )

    # Create platform owner sessions.
    op.create_table(
        "platform_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("platform_account_id", sa.Integer(), nullable=False),
        sa.Column("session_token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["platform_account_id"],
            ["platform_accounts.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_token_hash",
            name="uq_platform_sessions_token_hash",
        ),
    )
    op.create_index(
        "ix_platform_sessions_expires_at",
        "platform_sessions",
        ["expires_at"],
    )
    op.create_index(
        "ix_platform_sessions_id",
        "platform_sessions",
        ["id"],
    )
    op.create_index(
        "ix_platform_sessions_platform_account_id",
        "platform_sessions",
        ["platform_account_id"],
    )

    # Old Discord-based dashboard sessions are no longer valid.
    op.execute("DELETE FROM dashboard_sessions")

    # Replace the community User relationship with DashboardAccount.
    op.drop_index(
        "ix_dashboard_sessions_user_id",
        table_name="dashboard_sessions",
    )

    op.drop_constraint(
        "dashboard_sessions_user_id_fkey",
        "dashboard_sessions",
        type_="foreignkey",
    )

    op.drop_column("dashboard_sessions", "user_id")

    op.add_column(
        "dashboard_sessions",
        sa.Column("dashboard_account_id", sa.Integer(), nullable=False),
    )

    op.create_foreign_key(
        "fk_dashboard_sessions_dashboard_account",
        "dashboard_sessions",
        "dashboard_accounts",
        ["dashboard_account_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.create_index(
        "ix_dashboard_sessions_dashboard_account_id",
        "dashboard_sessions",
        ["dashboard_account_id"],
    )


def downgrade() -> None:
    # Existing sessions cannot be restored after the upgrade.
    op.execute("DELETE FROM dashboard_sessions")

    op.drop_index(
        "ix_dashboard_sessions_dashboard_account_id",
        table_name="dashboard_sessions",
    )

    op.drop_constraint(
        "fk_dashboard_sessions_dashboard_account",
        "dashboard_sessions",
        type_="foreignkey",
    )

    op.drop_column("dashboard_sessions", "dashboard_account_id")

    op.add_column(
        "dashboard_sessions",
        sa.Column("user_id", sa.Integer(), nullable=False),
    )

    op.create_foreign_key(
        "dashboard_sessions_user_id_fkey",
        "dashboard_sessions",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.create_index(
        "ix_dashboard_sessions_user_id",
        "dashboard_sessions",
        ["user_id"],
    )

    op.drop_index(
        "ix_platform_sessions_platform_account_id",
        table_name="platform_sessions",
    )
    op.drop_index(
        "ix_platform_sessions_id",
        table_name="platform_sessions",
    )
    op.drop_index(
        "ix_platform_sessions_expires_at",
        table_name="platform_sessions",
    )
    op.drop_table("platform_sessions")

    op.drop_index(
        "ix_dashboard_accounts_username",
        table_name="dashboard_accounts",
    )
    op.drop_index(
        "ix_dashboard_accounts_streamer_id",
        table_name="dashboard_accounts",
    )
    op.drop_index(
        "ix_dashboard_accounts_id",
        table_name="dashboard_accounts",
    )
    op.drop_table("dashboard_accounts")

    op.drop_index(
        "ix_platform_accounts_username",
        table_name="platform_accounts",
    )
    op.drop_index(
        "ix_platform_accounts_id",
        table_name="platform_accounts",
    )
    op.drop_table("platform_accounts")
