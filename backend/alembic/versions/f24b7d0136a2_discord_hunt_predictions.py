"""Discord prediction events and guesses for hunts.

Revision ID: f24b7d0136a2
Revises: e82c3b2d71f4
"""
from alembic import op
import sqlalchemy as sa
revision = "f24b7d0136a2"
down_revision = "e82c3b2d71f4"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("hunt_predictions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("streamer_id", sa.Integer(), sa.ForeignKey("streamers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hunt_id", sa.Integer(), sa.ForeignKey("bonus_hunts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("guild_id", sa.String(32), nullable=False),
        sa.Column("channel_id", sa.String(32), nullable=False),
        sa.Column("message_id", sa.String(32)),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("final_balance", sa.Numeric(20,2)),
        sa.Column("final_highest_x", sa.Numeric(20,4)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        sa.Column("results_announced_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("hunt_id", name="uq_hunt_prediction_one_event"))
    op.create_index("ix_hunt_predictions_streamer_id", "hunt_predictions", ["streamer_id"])
    op.create_index("ix_hunt_predictions_hunt_id", "hunt_predictions", ["hunt_id"])
    op.create_table("hunt_prediction_guesses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("prediction_id", sa.Integer(), sa.ForeignKey("hunt_predictions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("streamer_id", sa.Integer(), sa.ForeignKey("streamers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("discord_user_id", sa.String(32), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("value", sa.Numeric(20,4), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("prediction_id", "discord_user_id", "category", name="uq_hunt_guess_category_member"))
    op.create_index("ix_hunt_prediction_guesses_prediction_id", "hunt_prediction_guesses", ["prediction_id"])
    op.create_index("ix_hunt_prediction_guesses_streamer_id", "hunt_prediction_guesses", ["streamer_id"])

def downgrade():
    op.drop_table("hunt_prediction_guesses")
    op.drop_table("hunt_predictions")
