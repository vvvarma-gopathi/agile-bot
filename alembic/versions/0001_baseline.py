"""baseline: schema as created by Base.metadata.create_all() before migrations existed

Revision ID: 0001_baseline
Revises:
"""
from alembic import op  # noqa: F401

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing databases already contain this schema (created by create_all).
    pass


def downgrade() -> None:
    pass
