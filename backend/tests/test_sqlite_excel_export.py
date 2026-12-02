"""Regression coverage for the actual tracked Excel download routes in SQLite."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Auction, Base, Tender
from app.db.session import create_database_engine, get_db
from app.excel_api import ExportProgress, excel_download
from app.main import app


@pytest.fixture
def sqlite_engine(tmp_path):
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'export.db').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def client_with_data(sqlite_engine, monkeypatch):
    now = datetime.now(timezone.utc)
    with Session(sqlite_engine) as db:
        db.add_all([
            Auction(source_party_id="export-auction", auction_no="3105091263000008", auction_id="545030",
                    source="setad_main_estate", title="فروش چوب", category="movable",
                    province="گلستان", state="PUBLISHED", has_keyword_match=True,
                    site_show_start_at=now, proposal_deadline=now + timedelta(days=2),
                    base_total_price=Decimal("1250000"), raw_payload={}),
            Auction(source_party_id="export-clearance", title="حراج چوب", category="clearance",
                    source="setad_clearance_executive_agencies", province="گلستان",
                    state="PUBLISHED", has_keyword_match=True,
                    site_show_start_at=now, proposal_deadline=now + timedelta(days=2),
                    raw_payload={}),
            Tender(source_tender_id="export-tender", title="خرید چوب", province="گلستان",
                   state="PUBLISHED", has_keyword_match=True, public_notification_at=now,
                   proposal_deadline_at=now + timedelta(days=2), raw_payload={}),
        ])
        db.commit()

    def override_db():
        with Session(sqlite_engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, override_db)
    from app import main
    monkeypatch.setattr(main, "SessionLocal", lambda: Session(sqlite_engine))
    monkeypatch.setattr(main, "initialize_database", lambda: None)
    # Run the retention worker against the same isolated database.
    with TestClient(app, raise_server_exceptions=True) as client:
        yield client


@pytest.mark.parametrize("route,params,identity_column,expected", [
    ("auctions", {"category": "all", "categories": ["movable"], "recent_hours": 24},
     0, {"export-auction"}),
    ("auctions", {"category": "clearance"}, 0, {"export-clearance"}),
    ("tenders", {"province": "گلستان"}, 0, {"export-tender"}),
    ("tenders", {"recent_hours": 24}, 0, {"export-tender"}),
    ("search", {"matched_only": True}, 5, {"3105091263000008", "export-clearance", "export-tender"}),
    ("tenders", {"province": "no-matches"}, 0, set()),
])
@pytest.mark.parametrize("tracked", [True, False])
def test_excel_download_routes(client_with_data, route, params, identity_column, expected, tracked):
    params = dict(params)
    export_id = uuid4().hex
    if tracked:
        params["export_id"] = export_id
    response = client_with_data.get(f"/api/{route}/export.xlsx", params=params)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in response.headers["content-disposition"]
    workbook = load_workbook(BytesIO(response.content))
    try:
        sheet = workbook.active
        rows = list(sheet.values)
        assert {row[identity_column] for row in rows[1:]} == expected
        assert sheet.sheet_view.rightToLeft
        assert sheet.freeze_panes == "C2"
    finally:
        workbook.close()
    if tracked:
        assert client_with_data.get(f"/api/excel/progress/{export_id}").json() is None


def test_tracked_excel_uses_consistent_read_snapshot(sqlite_engine):
    with Session(sqlite_engine) as writer:
        writer.add(Auction(source_party_id="before", raw_payload={}))
        writer.commit()

    with Session(sqlite_engine) as reader:
        query = select(Auction).order_by(Auction.id)
        progress = ExportProgress()

        def rows():
            # Simulate a collector committing between the count and row reads.
            with Session(sqlite_engine) as writer:
                writer.add(Auction(source_party_id="after", raw_payload={}))
                writer.commit()
            for record in reader.scalars(query):
                yield [record.source_party_id]

        response = excel_download(
            reader, query, progress, "snapshot.xlsx", "Snapshot", "SnapshotTable",
            ["ID"], rows, widths=[22],
        )
        workbook = load_workbook(BytesIO(response.body))
        try:
            assert list(workbook.active.values) == [("ID",), ("before",)]
        finally:
            workbook.close()
        assert progress.snapshot.phase == "finalizing"
        assert progress.snapshot.processed == progress.snapshot.total == 1


def test_selected_export_cannot_bypass_deadline_and_auction_number_is_text(client_with_data, sqlite_engine):
    now = datetime.now(timezone.utc)
    with Session(sqlite_engine) as db:
        expired = Auction(source_party_id="expired-selected", proposal_deadline=now - timedelta(seconds=1), raw_payload={})
        unknown = Auction(source_party_id="unknown-selected", raw_payload={})
        db.add_all([expired, unknown])
        db.commit()
        active = db.scalar(select(Auction).where(Auction.source_party_id == "export-auction"))
        ids = [active.id, expired.id, unknown.id]
    response = client_with_data.post("/api/auctions/export.xlsx", json={"selected_ids": ids})
    assert response.status_code == 200
    sheet = load_workbook(BytesIO(response.content)).active
    assert list(sheet.values)[1][0:2] == ("export-auction", "3105091263000008")
    assert sheet.max_row == 2
    assert client_with_data.get("/api/auctions", params={"status": "archive"}).json()["total"] == 0


def test_manual_cleanup_requires_confirmation_and_clears_all_database_data(client_with_data, sqlite_engine, monkeypatch):
    from app import main
    from app.db.models import AppSetting, CollectionOperation, IngestionRun
    from app.services.keyword_settings import SETTING_KEY
    from sqlalchemy import func, text
    monkeypatch.setattr(main, "collection_states", {"global": main.initial_global_collection_state()})
    with Session(sqlite_engine) as db:
        db.add_all([
            Auction(source_party_id="cleanup-expired", raw_payload={},
                    proposal_deadline=datetime.now(timezone.utc) - timedelta(seconds=1)),
            Auction(source_party_id="cleanup-undated", raw_payload={}),
            AppSetting(key=SETTING_KEY, value={"keywords": ["آزمایشی"]}),
            IngestionRun(kind="auctions", status="success"),
            CollectionOperation(scope="test", strategy="full", status="completed",
                                started_at=datetime.now(timezone.utc), result={}),
        ])
        db.execute(text("CREATE TABLE legacy_judicial_haraj (id INTEGER)"))
        db.execute(text("INSERT INTO legacy_judicial_haraj VALUES (1)"))
        db.execute(text("CREATE TABLE auction_quarantine (id INTEGER)"))
        db.execute(text("INSERT INTO auction_quarantine VALUES (1)"))
        db.commit()
    endpoint = "/api/settings/database/cleanup"
    assert client_with_data.post(endpoint, json={"confirmed": False}).status_code == 422
    with Session(sqlite_engine) as db:
        assert db.scalar(select(func.count()).select_from(Auction)) > 0
    response = client_with_data.post(endpoint, json={"confirmed": True})
    assert response.status_code == 200
    assert response.json()["removed"]["auctions"] >= 4
    with Session(sqlite_engine) as db:
        for model in (Auction, Tender, AppSetting, IngestionRun, CollectionOperation):
            assert db.scalar(select(func.count()).select_from(model)) == 0
        for name in ("legacy_judicial_haraj", "auction_quarantine"):
            assert db.scalar(text(f"SELECT count(*) FROM {name}")) == 0
    assert client_with_data.get("/api/settings/keywords").json()["keywords"] != ["آزمایشی"]


def test_global_search_source_view_identity_and_failure_page(client_with_data, monkeypatch):
    from app import main
    from app.services.setad_source_view import SetadSourceError

    response = client_with_data.get("/api/search")
    assert response.status_code == 200, response.text
    rows = {row["record_type"] + ":" + row["record_number"]: row for row in response.json()["items"]}
    auction = rows["auction:3105091263000008"]
    assert auction["auction_id"] == "545030"
    assert auction["source"] == "setad_main_estate"
    assert all(row["auction_id"] is None for row in rows.values() if row["record_type"] == "tender")
    direct = client_with_data.get("/api/auctions", params={"category": "movable"})
    assert direct.status_code == 200
    assert any(item["source"] == "setad_main_estate" and item["auction_id"] == "545030" for item in direct.json()["items"])

    calls = []
    def fake_notice_view(auction_id, category):
        calls.append((auction_id, category))
        return "<html>notice detail</html>"

    path = f"/api/auctions/{auction['id']}/source-view"
    monkeypatch.setattr(main, "fetch_notice_view", fake_notice_view)
    detail = client_with_data.get(path)
    assert detail.status_code == 200
    assert "notice detail" in detail.text
    assert calls == [("545030", "movable")]

    def fail(_auction_id, _category):
        raise SetadSourceError("پاسخ ستاد نامعتبر بود")

    monkeypatch.setattr(main, "fetch_notice_view", fail)
    detail = client_with_data.get(path)
    assert detail.status_code == 502
    assert detail.headers["content-type"].startswith("text/html")
    assert "3105091263000008" in detail.text
    assert "نه پاسخ زنده" in detail.text
