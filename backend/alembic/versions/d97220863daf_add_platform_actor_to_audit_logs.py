
"""add platform actor to audit logs

Revision ID: d97220863daf
Revises: c34606349836
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d97220863daf"
down_revision: Union[str, Sequence[str], None] = "c34606349836"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "audit_logs",
        sa.Column("actor_platform_account_id", sa.Integer(), nullable=True),
    )

    op.create_index(
        "ix_audit_logs_actor_platform_account_id",
        "audit_logs",
        ["actor_platform_account_id"],
        unique=False,
    )

    op.create_foreign_key(
        "fk_audit_logs_actor_platform_account_id_platform_accounts",
        "audit_logs",
        "platform_accounts",
        ["actor_platform_account_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_audit_logs_actor_platform_account_id_platform_accounts",
        "audit_logs",
        type_="foreignkey",
    )

    op.drop_index(
        "ix_audit_logs_actor_platform_account_id",
        table_name="audit_logs",
    )

    op.drop_column("audit_logs", "actor_platform_account_id")
