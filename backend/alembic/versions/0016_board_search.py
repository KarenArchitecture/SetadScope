"""Independent keyword searches on the Central Board."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "board_search",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("run_id", sa.String(32), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("progress", JSONB, nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
    )


def downgrade():
    op.drop_table("board_search")
