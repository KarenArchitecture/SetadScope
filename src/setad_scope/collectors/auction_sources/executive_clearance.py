"""Request scope for the verified executive-agency Central Board haraj feed.

The previous mixed 341/343 configuration is retained as an inactive legacy
source. Scope is process-local, so concurrent HTTP jobs cannot share filters.
"""
import os

from .source import build_centralboard_clearance_source

LEGACY_SOURCE = build_centralboard_clearance_source("executive_agencies", legacy=True)
GOLESTAN_CITIES = (
    "422-210", "422-190", "422-40", "422-284", "422-293", "422-285",
    "422-292", "422-346", "422-165", "422-88", "422-279", "422-370", "422-177",
)
FILTER_ENV = "SETADSCOPE_EXECUTIVE_CLEARANCE_SCOPE"


def is_executive_clearance(source):
    return source.collection_group == "executive_agencies" and source.category == "clearance"


def request_filters():
    scope = os.environ.get(FILTER_ENV, "")
    if scope not in {"", "golestan"}:
        raise ValueError(f"Unsupported executive clearance scope: {scope}")
    return {"selectedCities": ",".join(GOLESTAN_CITIES)} if scope == "golestan" else {}
