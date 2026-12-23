"""chores (rotation, completion history), meals, shared expenses

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-23 22:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'b8c9d0e1f2a3'
down_revision: Union[str, Sequence[str], None] = 'a7b8c9d0e1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('tasks') as batch_op:
        # JSON list of user ids who take turns on a repeating reminder
        batch_op.add_column(sa.Column('rotation', sa.Text(), nullable=True))
    with op.batch_alter_table('households') as batch_op:
        batch_op.add_column(sa.Column('currency', sa.Text(), nullable=False, server_default='EUR'))

    op.create_table(
        'task_completions',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('task_id', sa.Text(), sa.ForeignKey('tasks.id', ondelete='CASCADE'), nullable=False),
        sa.Column('household_id', sa.Text(), sa.ForeignKey('households.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=True),
        sa.Column('assignee', sa.Text(), nullable=True),
        sa.Column('due_date', sa.Date(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index('ix_task_completions_household_time', 'task_completions', ['household_id', 'completed_at'])
    op.create_index('ix_task_completions_task', 'task_completions', ['task_id'])

    op.create_table(
        'meals',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('household_id', sa.Text(), sa.ForeignKey('households.id', ondelete='CASCADE'), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('slot', sa.Text(), nullable=False, server_default='dinner'),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('recipe_url', sa.Text(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_by', sa.Text(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index('ix_meals_household_day', 'meals', ['household_id', 'day'])

    op.create_table(
        'expenses',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('household_id', sa.Text(), sa.ForeignKey('households.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False, server_default='expense'),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('amount_cents', sa.Integer(), nullable=False),
        sa.Column('paid_by', sa.Text(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('created_by', sa.Text(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index('ix_expenses_household_day', 'expenses', ['household_id', 'day'])
    op.create_table(
        'expense_shares',
        sa.Column('expense_id', sa.Text(), sa.ForeignKey('expenses.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.Text(), sa.ForeignKey('users.id'), primary_key=True),
        sa.Column('share_cents', sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('expense_shares')
    op.drop_index('ix_expenses_household_day', table_name='expenses')
    op.drop_table('expenses')
    op.drop_index('ix_meals_household_day', table_name='meals')
    op.drop_table('meals')
    op.drop_index('ix_task_completions_task', table_name='task_completions')
    op.drop_index('ix_task_completions_household_time', table_name='task_completions')
    op.drop_table('task_completions')
    with op.batch_alter_table('households') as batch_op:
        batch_op.drop_column('currency')
    with op.batch_alter_table('tasks') as batch_op:
        batch_op.drop_column('rotation')
