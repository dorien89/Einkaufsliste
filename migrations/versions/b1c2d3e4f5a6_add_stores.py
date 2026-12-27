"""add stores table

Revision ID: b1c2d3e4f5a6
Revises: a0b1c2d3e4f5
Create Date: 2026-12-27 00:00:00.000000
"""
from alembic import op

revision = 'b1c2d3e4f5a6'
down_revision = 'a0b1c2d3e4f5'
branch_labels = None
depends_on = None


def upgrade():
    # The app may already have created the table via create_all()
    op.execute(
        "CREATE TABLE IF NOT EXISTS stores ("
        "id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "
        "name VARCHAR(100) NOT NULL UNIQUE, "
        "category_order TEXT)"
    )


def downgrade():
    op.execute("DROP TABLE IF EXISTS stores")
