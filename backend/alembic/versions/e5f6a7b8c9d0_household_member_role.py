"""add household_members.role

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-23 14:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('household_members') as batch_op:
        batch_op.add_column(sa.Column('role', sa.Text(), nullable=False, server_default='member'))
    # The creator owns the household...
    op.execute(
        "UPDATE household_members SET role = 'owner' WHERE EXISTS ("
        "SELECT 1 FROM households h WHERE h.id = household_members.household_id "
        "AND h.created_by = household_members.user_id)"
    )
    # ...and where the creator is no longer a member, the longest-standing member does.
    op.execute(
        "UPDATE household_members SET role = 'owner' WHERE NOT EXISTS ("
        "SELECT 1 FROM household_members o WHERE o.household_id = household_members.household_id "
        "AND o.role = 'owner') AND rowid = ("
        "SELECT m.rowid FROM household_members m WHERE m.household_id = household_members.household_id "
        "ORDER BY m.joined_at, m.user_id LIMIT 1)"
    )


def downgrade() -> None:
    with op.batch_alter_table('household_members') as batch_op:
        batch_op.drop_column('role')
