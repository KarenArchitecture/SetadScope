"""Archive explicitly identified judicial notices from the old mixed haraj feed.

Revision ID: 0015
Revises: 0014
"""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

SCOPE = """collection_group = 'executive_agencies'
    AND category = 'clearance' AND source = 'setad_clearance_executive_agencies'"""


def upgrade():
    # Preserve all original columns before removing rows from the active feed.
    op.execute("CREATE TABLE IF NOT EXISTS legacy_judicial_haraj AS SELECT * FROM auctions WHERE FALSE")
    predicate = SCOPE + " AND raw_payload ->> 'tagCode' = '341'"
    op.execute("INSERT INTO legacy_judicial_haraj SELECT * FROM auctions WHERE " + predicate)
    op.execute("DELETE FROM auctions WHERE " + predicate)
    op.execute(
        "UPDATE auctions SET source_url = 'https://fe.setadiran.ir/centralboard/?tagCode=343&boardCode=3' WHERE "
        + SCOPE + " AND raw_payload ->> 'tagCode' = '343'"
    )


def downgrade():
    # Keep the archive for audit; never silently reintroduce misclassified rows.
    pass
