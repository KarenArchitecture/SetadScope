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
                    document_deadline=now + timedelta(hours=12),
                    base_total_price=Decimal("1250000"), trust_amount=Decimal("250000"),
                    description="شرح داخلی برای تست", matched_keywords=["چوب"], raw_payload={}),
            Auction(source_party_id="export-clearance", auction_no="3105091263000009",
                    title="حراج چوب", category="clearance", item_reference_no="1406146",
                    source="setad_clearance_executive_agencies", province="گلستان",
                    state="PUBLISHED", has_keyword_match=True,
                    site_show_start_at=now, proposal_deadline=now + timedelta(days=2),
                    document_deadline=now + timedelta(hours=10), raw_payload={}),
            Tender(source_tender_id="export-tender", tender_number="T-2026-001",
                   title="خرید چوب", province="گلستان",
                   state="PUBLISHED", has_keyword_match=True, public_notification_at=now,
                   documents_deadline_at=now + timedelta(hours=8),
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
     0, {"3105091263000008"}),
    ("auctions", {"category": "clearance"}, 0, {"3105091263000009"}),
    ("tenders", {"province": "گلستان"}, 0, {"T-2026-001"}),
    ("tenders", {"recent_hours": 24}, 0, {"T-2026-001"}),
    ("search", {"matched_only": True}, 3, {"3105091263000008", "3105091263000009", "T-2026-001"}),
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
        assert rows[0][-1] == "لینک آگهی"
        assert "لینک منبع" not in rows[0]
        for row in sheet.iter_rows(min_row=2):
            link = row[-1]
            number = row[identity_column].value
            if number == "T-2026-001":
                assert link.hyperlink is None and link.value is None
            elif number == "3105091263000009":
                assert link.value == "مشاهده آگهی"
                assert "baseTradeId=1406146&" in link.hyperlink.target
                assert link.hyperlink.target.endswith("#/baseTradeDetail-0")
            else:
                assert link.hyperlink.target.startswith("http://testserver/api/auctions/")
                assert link.hyperlink.target.endswith("/source-view?notice=545030")
        assert sheet.sheet_view.rightToLeft
        assert sheet.freeze_panes == "C2"
    finally:
        workbook.close()
    if tracked:
        assert client_with_data.get(f"/api/excel/progress/{export_id}").json() is None


def test_auction_excel_uses_business_columns_and_includes_document_deadline_and_deposit(client_with_data):
    response = client_with_data.get("/api/auctions/export.xlsx", params={"category": "movable", "matched_only": False})
    assert response.status_code == 200
    sheet = load_workbook(BytesIO(response.content)).active
    headers = [cell.value for cell in sheet[1]]
    assert headers == [
        "شماره مزایده / حراج", "دسته", "عنوان", "عنوان مورد", "سازمان", "استان", "شهر",
        "تاریخ اعلام در سایت", "مهلت پیشنهاد", "مهلت دریافت اسناد",
        "مبلغ پایه", "مبلغ ودیعه", "تاریخ اعلام برنده", "تاریخ بازگشایی", "لینک آگهی",
    ]
    row = list(sheet.values)[1]
    assert row[9]
    assert row[11] == 250000
    assert "شروع پیشنهاد" not in headers
    assert not {"شناسه", "مجموعه", "نوع قیمت", "شرح کلی", "کلمات منطبق"}.intersection(headers)


def test_global_excel_includes_auction_document_deadline_and_deposit(client_with_data):
    response = client_with_data.get("/api/search/export.xlsx", params={"matched_only": True})
    assert response.status_code == 200
    sheet = load_workbook(BytesIO(response.content)).active
    headers = [cell.value for cell in sheet[1]]
    assert "مهلت دریافت اسناد" in headers
    assert "مبلغ ودیعه" in headers
    assert not {"شناسه رکورد", "مجموعه", "مرتبط با کلیدواژه‌ها"}.intersection(headers)
    values = list(sheet.values)
    number_column = headers.index("شماره آگهی")
    deposit_column = headers.index("مبلغ ودیعه")
    documents_column = headers.index("مهلت دریافت اسناد")
    rows = {row[number_column]: row for row in values[1:]}
    assert rows["3105091263000008"][deposit_column] == 250000
    assert rows["3105091263000008"][documents_column]


def test_clearance_date_backfill_repairs_existing_rows_and_is_idempotent(sqlite_engine):
    from app.services.auction_ingestion import backfill_clearance_window_dates
    from app.services.date_normalization import parse_setad_datetime

    payload = {
        "tagCode": 343,
        "insertDate": None,
        "jalaliFromProposalDate": "1405/09/16 - 08:30",
        "jalaliSendDeadlineDate": "1405/09/16 - 09:30",
        "jalaliDocumentDeadlineDate": "1405/09/16 - 08:00",
    }
    with Session(sqlite_engine) as db:
        row = Auction(
            source="setad_clearance_executive_agencies",
            source_party_id="clearance-backfill",
            category="clearance",
            collection_group="executive_agencies",
            raw_payload=payload,
        )
        db.add(row)
        db.commit()
        row_id = row.id

    with Session(sqlite_engine) as db:
        assert backfill_clearance_window_dates(db) == 1

    with Session(sqlite_engine) as db:
        row = db.get(Auction, row_id)
        expected_start = parse_setad_datetime("1405/09/16 08:30")
        expected_end = parse_setad_datetime("1405/09/16 09:30")
        expected_documents = parse_setad_datetime("1405/09/16 08:00")
        assert row.site_show_start_at == expected_start
        assert row.publish_start_at == expected_start
        assert row.proposal_start == expected_start
        assert row.proposal_deadline == expected_end
        assert row.site_show_end_at == expected_end
        assert row.document_deadline == expected_documents
        assert backfill_clearance_window_dates(db) == 0


def test_clearance_backfill_runs_when_only_document_deadline_is_missing(sqlite_engine):
    from app.services.auction_ingestion import backfill_clearance_window_dates
    from app.services.date_normalization import parse_setad_datetime

    with Session(sqlite_engine) as db:
        row = Auction(
            source="setad_clearance_executive_agencies",
            source_party_id="document-only-backfill",
            category="clearance",
            collection_group="executive_agencies",
            site_show_start_at=parse_setad_datetime("1405/09/16 08:30"),
            publish_start_at=parse_setad_datetime("1405/09/16 08:30"),
            proposal_start=parse_setad_datetime("1405/09/16 08:30"),
            proposal_deadline=parse_setad_datetime("1405/09/16 09:30"),
            site_show_end_at=parse_setad_datetime("1405/09/16 09:30"),
            document_deadline=None,
            raw_payload={"jalaliDocumentDeadlineDate": "1405/09/16 - 08:00"},
        )
        db.add(row)
        db.commit()
        row_id = row.id

    with Session(sqlite_engine) as db:
        assert backfill_clearance_window_dates(db) == 1
        assert db.get(Auction, row_id).document_deadline == parse_setad_datetime("1405/09/16 08:00")


def test_eauc_backfill_recovers_document_deadline_for_existing_auction(sqlite_engine):
    from app.services.auction_ingestion import backfill_document_deadlines
    from app.services.date_normalization import parse_setad_datetime

    with Session(sqlite_engine) as db:
        row = Auction(
            source="setad_main_estate",
            source_party_id="eauc-document-backfill",
            category="movable",
            document_deadline=None,
            raw_payload={
                "auctionParty": {
                    "id": 71,
                    "auction": {},
                    "receiptDocumentDate": "1405/09/20 09:00:00",
                },
            },
        )
        db.add(row)
        db.commit()
        row_id = row.id

    with Session(sqlite_engine) as db:
        assert backfill_document_deadlines(db) == 1
        assert db.get(Auction, row_id).document_deadline == parse_setad_datetime("1405/09/20 09:00:00")
        assert backfill_document_deadlines(db) == 0


def test_clearance_window_remains_active_until_end_then_is_purged(sqlite_engine):
    from app.services.retention import deadline_status, purge_expired

    start = datetime(2026, 12, 6, 6, 0, tzinfo=timezone.utc)
    deadline = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)
    before_deadline = datetime(2026, 12, 5, 17, 45, tzinfo=timezone.utc)

    with Session(sqlite_engine) as db:
        row = Auction(
            source="setad_clearance_executive_agencies",
            source_party_id="clearance-one-hour-window",
            category="clearance",
            proposal_start=start,
            proposal_deadline=deadline,
            raw_payload={},
        )
        db.add(row)
        db.commit()
        row_id = row.id

        assert deadline_status(row.proposal_deadline, before_deadline) == "active"
        assert purge_expired(db, now=before_deadline) == {"auctions": 0, "tenders": 0}
        db.commit()
        assert db.get(Auction, row_id) is not None

        assert deadline_status(deadline, deadline) == "expired"
        assert purge_expired(db, now=deadline) == {"auctions": 1, "tenders": 0}
        db.commit()
        assert db.get(Auction, row_id) is None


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
    assert list(sheet.values)[1][0:2] == ("3105091263000008", "منقول")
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


def test_board_clearance_link_matches_workbook(monkeypatch):
    from app import board_api

    item = {"card": {"boardCode": 3, "tagCode": 31, "partyNumber": "1406146", "number": "3005106161000229"},
            "keywords": ["اشجار"]}
    row = board_api.listing(item, 0, ["اشجار"])
    assert row["source_url"] == (
        "https://fe.setadiran.ir/setadproposal/public?appType=955&tradeType=1063"
        "&baseTradeId=1406146&comeFromApp=board&page=tradeDetail#/baseTradeDetail-0"
    )
    monkeypatch.setattr(board_api, "board_rows", lambda db, batch: {"items": [row]})
    payload = board_api.BoardExport(ids=[row["id"]], batch="test")
    progress = ExportProgress()
    response = board_api.export_board(payload, db=None, progress=progress)
    assert progress.snapshot.phase == "finalizing"
    assert progress.snapshot.processed == progress.snapshot.total == 1
    sheet = load_workbook(BytesIO(response.body)).active
    assert sheet.cell(1, sheet.max_column).value == "لینک آگهی"
    assert sheet.cell(2, sheet.max_column).hyperlink.target == row["source_url"]
    item["card"]["boardCode"] = 1
    assert board_api.listing(item, 0, [])["source_url"] is None
    item["card"]["boardCode"] = 3
    item["card"]["partyNumber"] = None
    assert board_api.listing(item, 0, [])["source_url"] is None
