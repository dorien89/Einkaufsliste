"""add shopping_checks table

Revision ID: a0b1c2d3e4f5
Revises: 9c0d1e2f3a4b
Create Date: 2026-12-27 00:00:00.000000
"""
from alembic import op

revision = 'a0b1c2d3e4f5'
down_revision = '9c0d1e2f3a4b'
branch_labels = None
depends_on = None


def upgrade():
    # The app may already have created the table via create_all()
    op.execute("CREATE TABLE IF NOT EXISTS shopping_checks (key VARCHAR(300) NOT NULL PRIMARY KEY)")


def downgrade():
    op.execute("DROP TABLE IF EXISTS shopping_checks")
