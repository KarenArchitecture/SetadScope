"""Page-level stopping rules for collection jobs started by the API."""
import json
import os
from datetime import datetime
from pathlib import Path


def requested_publication_order(field):
    """Request chronological order for date windows, not for legacy scans."""
    if json.loads(os.getenv("SETADSCOPE_SCAN_BOUNDARY", "{}")).get("lower"):
        return field
    return None


class ScanBoundary:
    def __init__(self):
        config = json.loads(os.getenv("SETADSCOPE_SCAN_BOUNDARY", "{}"))
        known_file = config.get("known_file")
        entries = json.loads(Path(known_file).read_text(encoding="utf-8")) if known_file else []
        self.known = {tuple(entry) if isinstance(entry, list) else entry for entry in entries}
        self.lower = datetime.fromisoformat(config["lower"]) if config.get("lower") else None
        self.previous = None
        self.descending = True

    def reached(self, rows, project):
        if not self.known and self.lower is None:
            return False
        items = [project(row)[0] for row in rows]
        if self.known:
            return any(item and (
                (item["source"], item["source_party_id"]) if "source_party_id" in item
                else item["source_tender_id"]
            ) in self.known for item in items)
        for item in items:
            date = item and (item.get("site_show_start_at") or item.get("publish_start_at")
                             or item.get("public_notification_at"))
            if date is None or (self.previous is not None and date > self.previous):
                self.descending = False
            self.previous = date
        return bool(self.descending and self.previous and self.previous < self.lower)
