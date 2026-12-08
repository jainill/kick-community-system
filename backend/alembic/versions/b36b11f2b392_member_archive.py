"""Preserve historical membership identity after targeted removal."""
from alembic import op
import sqlalchemy as sa

revision = "b36b11f2b392"
down_revision = "b36b01f2b391"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("archived_discord_id", sa.String(32), nullable=True))
    op.add_column("users", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_archive_identity", "users", ["streamer_id", "archived_discord_id", "archived_at"])


def downgrade():
    # Do not discard historical identities or blindly restore uniqueness when a
    # previously removed Discord account has registered again.
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM users WHERE archived_at IS NOT NULL")).scalar():
        raise RuntimeError("Archived registrations exist; reviewed recovery required before downgrade.")
    op.drop_index("ix_users_archive_identity", table_name="users")
    op.drop_column("users", "archived_at")
    op.drop_column("users", "archived_discord_id")
