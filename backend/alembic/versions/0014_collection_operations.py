"""Persist collection operation history.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "collection_operations",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("scope", sa.String(160), nullable=False),
        sa.Column("strategy", sa.String(24), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
    )
    op.create_index("ix_collection_operations_scope_status_finished", "collection_operations",
                    ["scope", "status", "finished_at"])


def downgrade():
    op.drop_table("collection_operations")
