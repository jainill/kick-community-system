
"""add streamer to discord oauth states

Revision ID: d337d274b36b
Revises: 70e97ab1b4b8
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd337d274b36b'
down_revision: Union[str, Sequence[str], None] = '70e97ab1b4b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Invalidate any pending OAuth login attempts.
    op.execute("DELETE FROM discord_oauth_states")

    op.add_column(
        'discord_oauth_states',
        sa.Column('streamer_id', sa.Integer(), nullable=False),
    )

    op.create_index(
        'ix_discord_oauth_states_streamer_id',
        'discord_oauth_states',
        ['streamer_id'],
        unique=False,
    )

    op.create_foreign_key(
        'fk_discord_oauth_states_streamer_id_streamers',
        'discord_oauth_states',
        'streamers',
        ['streamer_id'],
        ['id'],
        ondelete='CASCADE',
    )


def downgrade() -> None:
    op.drop_constraint(
        'fk_discord_oauth_states_streamer_id_streamers',
        'discord_oauth_states',
        type_='foreignkey',
    )

    op.drop_index(
        'ix_discord_oauth_states_streamer_id',
        table_name='discord_oauth_states',
    )

    op.drop_column(
        'discord_oauth_states',
        'streamer_id',
    )
