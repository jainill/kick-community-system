
"""align giveaway table with current model

Revision ID: 9622da1da032
Revises: 28527f7d9a90
"""

from alembic import op
import sqlalchemy as sa


revision = "9622da1da032"
down_revision = "28527f7d9a90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_giveaways_status", table_name="giveaways")

    op.drop_column("giveaways", "title")
    op.drop_column("giveaways", "description")
    op.drop_column("giveaways", "duration_seconds")
    op.drop_column("giveaways", "winner_count")
    op.drop_column("giveaways", "status")
    op.drop_column("giveaways", "eligibility_rules")
    op.drop_column("giveaways", "allow_duplicate_entries")
    op.drop_column("giveaways", "started_at")
    op.drop_column("giveaways", "ends_at")
    op.drop_column("giveaways", "completed_at")
    op.drop_column("giveaways", "created_by_user_id")
    op.drop_column("giveaways", "updated_at")

    op.add_column(
        "giveaways",
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column(
        "giveaways",
        sa.Column("winner_user_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "giveaways",
        sa.Column(
            "winner_rainbet_username",
            sa.String(length=100),
            nullable=True,
        ),
    )
    op.add_column(
        "giveaways",
        sa.Column(
            "ended_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.create_foreign_key(
        "fk_giveaways_winner_user_id_users",
        "giveaways",
        "users",
        ["winner_user_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_giveaways_winner_user_id_users",
        "giveaways",
        type_="foreignkey",
    )

    op.drop_column("giveaways", "ended_at")
    op.drop_column("giveaways", "winner_rainbet_username")
    op.drop_column("giveaways", "winner_user_id")
    op.drop_column("giveaways", "is_active")

    op.add_column(
        "giveaways",
        sa.Column("title", sa.String(length=150), nullable=False, server_default=""),
    )
    op.add_column("giveaways", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "giveaways",
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="3600"),
    )
    op.add_column(
        "giveaways",
        sa.Column("winner_count", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "giveaways",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
    )
    op.add_column(
        "giveaways",
        sa.Column("eligibility_rules", sa.JSON(), nullable=True),
    )
    op.add_column(
        "giveaways",
        sa.Column(
            "allow_duplicate_entries",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column("giveaways", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("giveaways", sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("giveaways", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("giveaways", sa.Column("created_by_user_id", sa.Integer(), nullable=True))
    op.add_column(
        "giveaways",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index("ix_giveaways_status", "giveaways", ["status"], unique=False)

    op.alter_column("giveaways", "title", server_default=None)
    op.alter_column("giveaways", "duration_seconds", server_default=None)
    op.alter_column("giveaways", "winner_count", server_default=None)
    op.alter_column("giveaways", "status", server_default=None)
    op.alter_column("giveaways", "allow_duplicate_entries", server_default=None)
    op.alter_column("giveaways", "updated_at", server_default=None)

    op.create_foreign_key(
        "giveaways_created_by_user_id_fkey",
        "giveaways",
        "users",
        ["created_by_user_id"],
        ["id"],
    )
