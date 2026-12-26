"""add kluzo_mismatches (what Kluzo, asked in shadow, would not have allowed)

Revision ID: e2f3a4b5c6d8
Revises: d1e2f3a4b5c6
Create Date: 2026-12-26 12:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'e2f3a4b5c6d8'
down_revision: Union[str, Sequence[str], None] = 'd1e2f3a4b5c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'kluzo_mismatches',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('permission', sa.Text(), nullable=False),
        sa.Column('resource', sa.Text(), nullable=False),
        sa.Column('route', sa.Text(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('decision_id', sa.Text(), nullable=True),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('first_at', sa.DateTime(), nullable=False),
        sa.Column('last_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'permission', 'resource', 'route', 'reason'),
    )
    op.create_index('ix_kluzo_mismatches_last_at', 'kluzo_mismatches', ['last_at'])


def downgrade() -> None:
    op.drop_index('ix_kluzo_mismatches_last_at', table_name='kluzo_mismatches')
    op.drop_table('kluzo_mismatches')
