"""Rebuild the persisted keyword index when matching rules change."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AppSetting, Auction, Tender
from app.services.keyword_matching import MATCHER_VERSION, matched_keywords
from app.services.keyword_settings import configured_keywords

INDEX_VERSION_KEY = "keyword_matcher_version"


def reindex_keyword_matches(db: Session, keywords: tuple[str, ...] | None = None) -> dict[str, int]:
    """Recompute relevance for existing notices using the current matching rules."""
    active_keywords = keywords or configured_keywords(db)
    changed = {"auctions": 0, "tenders": 0}

    auction_rows = db.scalars(select(Auction).execution_options(yield_per=500))
    for row in auction_rows:
        raw = row.raw_payload if isinstance(row.raw_payload, dict) else {}
        details = raw.get("auctionParty") if row.category == "movable" else raw
        details = details if isinstance(details, dict) else {}
        found = matched_keywords(
            row.title, row.description, row.item_title, row.asset_type,
            details.get("address"), details.get("visitAddress"), raw.get("categoryName"),
            keywords=active_keywords,
        )
        has_match = bool(found)
        if row.has_keyword_match != has_match or row.matched_keywords != found:
            row.has_keyword_match = has_match
            row.matched_keywords = found
            changed["auctions"] += 1

    tender_rows = db.scalars(select(Tender).execution_options(yield_per=500))
    for row in tender_rows:
        found = matched_keywords(row.title, row.description, row.type_name, keywords=active_keywords)
        has_match = bool(found)
        if row.has_keyword_match != has_match or row.matched_keywords != found:
            row.has_keyword_match = has_match
            row.matched_keywords = found
            changed["tenders"] += 1

    marker = db.get(AppSetting, INDEX_VERSION_KEY)
    if marker is None:
        db.add(AppSetting(key=INDEX_VERSION_KEY, value={"version": MATCHER_VERSION}))
    else:
        marker.value = {"version": MATCHER_VERSION}
    return changed


def ensure_keyword_match_index(db: Session) -> dict[str, int] | None:
    """Reindex once after a matcher release; subsequent starts are inexpensive."""
    marker = db.get(AppSetting, INDEX_VERSION_KEY)
    if marker and isinstance(marker.value, dict) and marker.value.get("version") == MATCHER_VERSION:
        return None
    changed = reindex_keyword_matches(db)
    db.commit()
    return changed
