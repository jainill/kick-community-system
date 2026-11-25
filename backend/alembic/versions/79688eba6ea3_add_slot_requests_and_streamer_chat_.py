"""Add slot requests and streamer chat settings.

Revision ID: 79688eba6ea3
Revises: 9622da1da032
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "79688eba6ea3"
down_revision: Union[str, Sequence[str], None] = "9622da1da032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Streamer-specific chat command configuration
    op.create_table(
        "streamer_chat_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "streamer_id",
            sa.Integer(),
            sa.ForeignKey("streamers.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "slot_command",
            sa.String(30),
            nullable=False,
        ),
        sa.Column(
            "slot_command_enabled",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    # Slot requests submitted by registered community members
    op.create_table(
        "slot_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "streamer_id",
            sa.Integer(),
            sa.ForeignKey("streamers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kick_username", sa.String(100), nullable=False),
        sa.Column("slot_name", sa.String(150), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.create_index(
        "ix_slot_requests_id",
        "slot_requests",
        ["id"],
    )

    op.create_index(
        "ix_slot_requests_streamer_id",
        "slot_requests",
        ["streamer_id"],
    )

    op.create_index(
        "ix_slot_requests_user_id",
        "slot_requests",
        ["user_id"],
    )

    op.create_index(
        "ix_slot_queue_order",
        "slot_requests",
        ["streamer_id", "status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_slot_queue_order", table_name="slot_requests")
    op.drop_index("ix_slot_requests_user_id", table_name="slot_requests")
    op.drop_index("ix_slot_requests_streamer_id", table_name="slot_requests")
    op.drop_index("ix_slot_requests_id", table_name="slot_requests")

    op.drop_table("slot_requests")
    op.drop_table("streamer_chat_settings")
