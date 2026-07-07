"""Initial schema: tenders, filters, actions_log

Revision ID: 001
Revises: 
Create Date: 2026-07-07

"""
from alembic import op
import sqlalchemy as sa

revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'tenders',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('source', sa.String(50), nullable=False, index=True),
        sa.Column('external_id', sa.String(100), nullable=False, unique=True, index=True),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('description', sa.Text()),
        sa.Column('customer', sa.String(300)),
        sa.Column('price', sa.Float()),
        sa.Column('region', sa.String(200)),
        sa.Column('okpd_code', sa.String(50)),
        sa.Column('deadline', sa.DateTime()),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('contact_email', sa.String(200)),
        sa.Column('fetched_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(30), nullable=False, server_default='new', index=True),
    )

    op.create_table(
        'filters',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('keyword_list', sa.JSON(), nullable=False, server_default='[]'),
        sa.Column('price_min', sa.Float()),
        sa.Column('price_max', sa.Float()),
        sa.Column('region', sa.String(200)),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    op.create_table(
        'actions_log',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('tender_id', sa.Integer(), sa.ForeignKey('tenders.id', ondelete='SET NULL')),
        sa.Column('action_type', sa.String(50), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('details', sa.JSON()),
    )


def downgrade() -> None:
    op.drop_table('actions_log')
    op.drop_table('filters')
    op.drop_table('tenders')
