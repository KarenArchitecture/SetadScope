"""Live-opportunity retention policy, shared by SQLite and PostgreSQL."""
from datetime import datetime, timezone

from sqlalchemy import delete, inspect, text

from app.db.models import Auction, Base, Tender


def future_deadline(column):
    return column > datetime.now(timezone.utc)


def deadline_status(deadline, now=None):
    if deadline is None:
        return "unknown"
    return "active" if deadline > (now or datetime.now(timezone.utc)) else "expired"


def purge_expired(db, now=None):
    now = now or datetime.now(timezone.utc)
    auctions = db.execute(delete(Auction).where(Auction.proposal_deadline <= now)).rowcount
    tenders = db.execute(delete(Tender).where(Tender.proposal_deadline_at <= now)).rowcount
    # Old mixed judicial feed is an audit table, not an active listing source.
    # Apply the same confirmed-expiry policy there when it exists.
    if inspect(db.connection()).has_table("legacy_judicial_haraj"):
        cutoff = now
        if db.get_bind().dialect.name == "sqlite":
            cutoff = now.astimezone(timezone.utc).replace(tzinfo=None).isoformat(sep=" ")
        db.execute(text("DELETE FROM legacy_judicial_haraj WHERE proposal_deadline <= :cutoff"), {"cutoff": cutoff})
    return {"auctions": auctions, "tenders": tenders}



def clear_database(db):
    """Delete all application data, preserving schema and migration bookkeeping."""
    removed = {}
    for table in reversed(Base.metadata.sorted_tables):
        removed[table.name] = db.execute(table.delete()).rowcount
    inspector = inspect(db.connection())
    for name in ("legacy_judicial_haraj", "auction_quarantine"):
        if inspector.has_table(name):
            removed[name] = db.execute(text(f"DELETE FROM {name}")).rowcount
    return removed
