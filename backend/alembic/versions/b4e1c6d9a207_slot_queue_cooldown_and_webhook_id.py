"""Slot call cooldown and Kick webhook idempotency.

Revision ID: b4e1c6d9a207
Revises: 79688eba6ea3
"""
from alembic import op
import sqlalchemy as sa

revision = "b4e1c6d9a207"
down_revision = "79688eba6ea3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("streamer_chat_settings", sa.Column(
        "cooldown_minutes", sa.Integer(), nullable=False, server_default="60"
    ))
    op.create_check_constraint(
        "ck_slot_cooldown_nonnegative", "streamer_chat_settings", "cooldown_minutes >= 0"
    )
    op.create_table(
        "slot_cooldowns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("streamer_id", sa.Integer(), sa.ForeignKey("streamers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("last_request_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("streamer_id", "user_id", name="uq_slot_cooldowns_streamer_user"),
    )
    op.add_column("slot_requests", sa.Column(
        "kick_message_id", sa.String(length=100), nullable=True
    ))
    op.create_unique_constraint(
        "uq_slot_request_webhook_message", "slot_requests",
        ["streamer_id", "kick_message_id"]
    )


def downgrade():
    op.drop_constraint("uq_slot_request_webhook_message", "slot_requests", type_="unique")
    op.drop_column("slot_requests", "kick_message_id")
    op.drop_table("slot_cooldowns")
    op.drop_constraint("ck_slot_cooldown_nonnegative", "streamer_chat_settings", type_="check")
    op.drop_column("streamer_chat_settings", "cooldown_minutes")
