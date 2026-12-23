"""add tasks.recurrence_anchor

Revision ID: d4e5f6a7b8c9
Revises: c1a2b3d4e5f6
Create Date: 2026-12-23 10:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c1a2b3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('tasks') as batch_op:
        batch_op.add_column(sa.Column('recurrence_anchor', sa.Date(), nullable=True))
    # Existing series restart from their current due date. One that already
    # drifted (31 Jan -> 28 Feb -> 28 Mar) stays on its current day; editing the
    # due date re-anchors it.
    op.execute(
        "UPDATE tasks SET recurrence_anchor = due_date "
        "WHERE recurrence_rule IS NOT NULL AND due_date IS NOT NULL"
    )


def downgrade() -> None:
    with op.batch_alter_table('tasks') as batch_op:
        batch_op.drop_column('recurrence_anchor')
