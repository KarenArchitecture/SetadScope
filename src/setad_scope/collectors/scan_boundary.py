"""Page-level stopping rules for collection jobs started by the API."""
import json
import os
from datetime import datetime


def requested_publication_order(field):
    """Request chronological order for date windows, not for legacy scans."""
    if json.loads(os.getenv("SETADSCOPE_SCAN_BOUNDARY", "{}")).get("lower"):
        return field
    return None


class ScanBoundary:
    def __init__(self):
        config = json.loads(os.getenv("SETADSCOPE_SCAN_BOUNDARY", "{}"))
        self.anchor = config.get("anchor")
        self.lower = datetime.fromisoformat(config["lower"]) if config.get("lower") else None
        self.previous = None
        self.descending = True

    def reached(self, rows, project):
        if self.anchor is None and self.lower is None:
            return False
        items = [project(row)[0] for row in rows]
        if self.anchor is not None:
            return any(item and (item.get("source_party_id") or item.get("source_tender_id"))
                       == self.anchor for item in items)
        for item in items:
            date = item and (item.get("site_show_start_at") or item.get("publish_start_at")
                             or item.get("public_notification_at"))
            if date is None or (self.previous is not None and date > self.previous):
                self.descending = False
            self.previous = date
        return bool(self.descending and self.previous and self.previous < self.lower)
