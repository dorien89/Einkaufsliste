"""add recipe_tags and app_values tables

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2026-12-27 00:00:00.000000
"""
from alembic import op

revision = 'c2d3e4f5a6b7'
down_revision = 'b1c2d3e4f5a6'
branch_labels = None
depends_on = None


def upgrade():
    # The app may already have created the tables via create_all()
    op.execute(
        "CREATE TABLE IF NOT EXISTS recipe_tags ("
        "recipe_id INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE, "
        "tag VARCHAR(50) NOT NULL, "
        "PRIMARY KEY (recipe_id, tag))"
    )
    op.execute(
        "CREATE TABLE IF NOT EXISTS app_values ("
        "key VARCHAR(50) NOT NULL PRIMARY KEY, value TEXT NOT NULL)"
    )


def downgrade():
    op.execute("DROP TABLE IF EXISTS recipe_tags")
    op.execute("DROP TABLE IF EXISTS app_values")
