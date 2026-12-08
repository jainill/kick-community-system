"""Add per-item calendar purchase limit period; existing items remain lifetime."""
from alembic import op
import sqlalchemy as sa
revision = 'c37d21f2b397'
down_revision = 'c37d01f2b396'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('shop_items', sa.Column('per_user_limit_period', sa.String(12), nullable=False, server_default='lifetime'))
    op.create_check_constraint('ck_shop_item_user_limit_period', 'shop_items', "per_user_limit_period IN ('lifetime', 'daily', 'weekly', 'monthly')")

def downgrade():
    op.drop_constraint('ck_shop_item_user_limit_period', 'shop_items', type_='check')
    op.drop_column('shop_items', 'per_user_limit_period')
