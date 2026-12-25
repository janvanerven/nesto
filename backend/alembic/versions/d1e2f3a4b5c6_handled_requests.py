"""add handled_requests (changes that came with a request_id)

Revision ID: d1e2f3a4b5c6
Revises: b1c2d3e4f5a7
Create Date: 2026-12-25 12:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'd1e2f3a4b5c6'
down_revision: Union[str, Sequence[str], None] = 'b1c2d3e4f5a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'handled_requests',
        sa.Column('caller', sa.Text(), nullable=False),
        sa.Column('request_id', sa.Text(), nullable=False),
        sa.Column('tool', sa.Text(), nullable=False),
        sa.Column('fingerprint', sa.Text(), nullable=False),
        sa.Column('status', sa.Integer(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('caller', 'request_id'),
    )
    op.create_index('ix_handled_requests_created_at', 'handled_requests', ['created_at'])


def downgrade() -> None:
    op.drop_index('ix_handled_requests_created_at', table_name='handled_requests')
    op.drop_table('handled_requests')
