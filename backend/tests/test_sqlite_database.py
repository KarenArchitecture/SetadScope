from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import AppSetting, Auction, Base, CollectionOperation, Tender
from app.db.session import create_database_engine
from app.services.auction_ingestion import import_auction_pages
from app.services.tender_ingestion import import_tender_pages


@pytest.fixture
def sqlite_session(tmp_path):
    database_path = tmp_path / "setadscope-test.db"
    engine = create_database_engine(f"sqlite:///{database_path.as_posix()}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine, expire_on_commit=False) as session:
            yield session
    finally:
        engine.dispose()


def test_sqlite_schema_json_and_timezone_round_trip(sqlite_session):
    original = datetime(
        2026, 11, 30, 12, 30,
        tzinfo=timezone(timedelta(hours=3, minutes=30)),
    )
    auction = Auction(
        source="setad_main_estate",
        source_party_id="sqlite-roundtrip-auction",
        collection_group="executive_agencies",
        category="movable",
        title="فروش چوب",
        proposal_deadline=original,
        matched_keywords=["چوب"],
        raw_payload={"nested": {"values": [1, True, "چوب"]}},
    )
    tender = Tender(
        source="setad_tender",
        source_tender_id="sqlite-roundtrip-tender",
        title="تأمین چوب",
        public_notification_at=original,
        matched_keywords=["چوب"],
        raw_payload={"nested": {"enabled": True}},
    )
    setting = AppSetting(key="sqlite-test", value={"keywords": ["چوب"]})
    operation = CollectionOperation(
        scope="sqlite-test",
        strategy="incremental",
        started_at=original,
        status="completed",
        result={"sources": ["auctions", "tenders"]},
    )
    sqlite_session.add_all([auction, tender, setting, operation])
    sqlite_session.commit()
    sqlite_session.expire_all()

    stored_auction = sqlite_session.scalar(
        select(Auction).where(Auction.source_party_id == "sqlite-roundtrip-auction")
    )
    stored_tender = sqlite_session.scalar(
        select(Tender).where(Tender.source_tender_id == "sqlite-roundtrip-tender")
    )
    stored_setting = sqlite_session.get(AppSetting, "sqlite-test")
    stored_operation = sqlite_session.scalar(
        select(CollectionOperation).where(CollectionOperation.scope == "sqlite-test")
    )

    expected_utc = original.astimezone(timezone.utc)
    assert stored_auction.proposal_deadline == expected_utc
    assert stored_auction.proposal_deadline.tzinfo == timezone.utc
    assert stored_tender.public_notification_at == expected_utc
    assert stored_tender.public_notification_at.tzinfo == timezone.utc
    assert stored_auction.raw_payload["nested"]["values"] == [1, True, "چوب"]
    assert stored_tender.raw_payload["nested"]["enabled"] is True
    assert stored_setting.value == {"keywords": ["چوب"]}
    assert stored_operation.result == {"sources": ["auctions", "tenders"]}


def test_sqlite_boolean_and_json_server_defaults_are_native(sqlite_session):
    sqlite_session.execute(
        text(
            "INSERT INTO auctions (source, source_party_id, collection_group, category, matched_keywords, raw_payload) "
            "VALUES ('setad_main_estate', 'sqlite-default-auction', "
            "'executive_agencies', 'movable', '[]', '{}')"
        )
    )
    sqlite_session.execute(
        text(
            "INSERT INTO tenders (source, source_tender_id, raw_payload) "
            "VALUES ('setad_tender', 'sqlite-default-tender', '{}')"
        )
    )
    sqlite_session.commit()

    auction = sqlite_session.scalar(
        select(Auction).where(Auction.source_party_id == "sqlite-default-auction")
    )
    tender = sqlite_session.scalar(
        select(Tender).where(Tender.source_tender_id == "sqlite-default-tender")
    )
    assert auction.has_keyword_match is False
    assert tender.has_keyword_match is False
    assert tender.matched_keywords == []


def test_auction_and_tender_ingestion_use_sqlite_upserts(sqlite_session, tmp_path):
    future = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y/%m/%d %H:%M:%S")
    auction_record = {
        "auctionParty": {
            "id": 980001,
            "title": "چوب جنگلی",
            "itemGroupName": "چوب",
            "baseTotalPrice": "1250000",
            "visitCity": {"name": "گرگان", "province": {"name": "گلستان"}},
            "auction": {
                "id": 870001,
                "auctionNo": "SQLITE-A-1",
                "title": "فروش چوب جنگلی",
                "fromProposalDate": "1405/09/01 09:00:00",
                "toProposalDate": future,
                "fromSiteShowDate": "1405/08/30 09:00:00",
                "auctioneer": {"name": "سازمان آزمایشی"},
            },
        }
    }
    auction_path = tmp_path / "auction-page.json"
    auction_path.write_text(
        json.dumps({"gridModel": [auction_record]}, ensure_ascii=False),
        encoding="utf-8",
    )

    tender_record = {
        "id": 980002,
        "number": "SQLITE-T-1",
        "title": "تأمین چوب جنگلی",
        "typeName": "مناقصه عمومی",
        "organization": "سازمان آزمایشی",
        "operationProvinceName": "گلستان",
        "operationCityName": "گرگان",
        "publicNotificationDate": "1405/09/01 09:00:00",
        "documentsDeadlineDate": "1405/09/10 12:00:00",
        "proposalDeadlineDate": future,
    }
    tender_path = tmp_path / "tender-page.json"
    tender_path.write_text(
        json.dumps({"gridModel": [tender_record]}, ensure_ascii=False),
        encoding="utf-8",
    )

    first_auction = import_auction_pages(sqlite_session, [auction_path], "movable")
    second_auction = import_auction_pages(sqlite_session, [auction_path], "movable")
    auction_record["auctionParty"]["auction"]["title"] = "فروش چوب جنگلی به‌روزشده"
    auction_path.write_text(
        json.dumps({"gridModel": [auction_record]}, ensure_ascii=False),
        encoding="utf-8",
    )
    changed_auction = import_auction_pages(sqlite_session, [auction_path], "movable")

    first_tender = import_tender_pages(sqlite_session, [tender_path])
    second_tender = import_tender_pages(sqlite_session, [tender_path])
    tender_record["title"] = "تأمین چوب جنگلی به‌روزشده"
    tender_path.write_text(
        json.dumps({"gridModel": [tender_record]}, ensure_ascii=False),
        encoding="utf-8",
    )
    changed_tender = import_tender_pages(sqlite_session, [tender_path])

    assert first_auction["changed"] == 1
    assert second_auction["unchanged"] == 1
    assert changed_auction["changed"] == 1
    assert first_tender["changed"] == 1
    assert second_tender["unchanged"] == 1
    assert changed_tender["changed"] == 1

    stored_auction = sqlite_session.scalar(
        select(Auction).where(Auction.source_party_id == "980001")
    )
    stored_tender = sqlite_session.scalar(
        select(Tender).where(Tender.source_tender_id == "980002")
    )
    assert stored_auction.title == "فروش چوب جنگلی به‌روزشده"
    assert stored_tender.title == "تأمین چوب جنگلی به‌روزشده"


def test_sqlite_engine_enables_wal_and_busy_timeout(tmp_path):
    database_path = tmp_path / "pragmas.db"
    engine = create_database_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA journal_mode").scalar_one().lower() == "wal"
            assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one() == 30000
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    finally:
        engine.dispose()



def test_sqlite_database_bootstrap_creates_runtime_schema(tmp_path, monkeypatch):
    from sqlalchemy import inspect
    from app.db import session as database_session

    database_path = tmp_path / "bootstrap.db"
    engine = create_database_engine(f"sqlite:///{database_path.as_posix()}")
    monkeypatch.setattr(database_session, "DATABASE_BACKEND", "sqlite")
    monkeypatch.setattr(database_session, "engine", engine)
    try:
        database_session.initialize_database()
        tables = set(inspect(engine).get_table_names())
        assert {
            "auctions",
            "tenders",
            "ingestion_runs",
            "app_settings",
            "collection_operations",
        }.issubset(tables)
    finally:
        engine.dispose()


def test_sqlite_url_uses_portable_data_directory(tmp_path, monkeypatch):
    from sqlalchemy.engine import make_url
    from app.db.session import resolve_database_url

    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SETADSCOPE_DB_BACKEND", "sqlite")
    monkeypatch.setenv("SETADSCOPE_DATA_DIR", str(tmp_path))

    resolved = make_url(resolve_database_url())
    assert resolved.get_backend_name() == "sqlite"
    assert resolved.database == (tmp_path / "setadscope.db").as_posix()
    assert (tmp_path / "setadscope.db").parent.is_dir()


def test_legacy_judicial_haraj_is_archived_without_removing_valid_or_unknown_rows(sqlite_session):
    from app.db.session import quarantine_sqlite_judicial_haraj

    for identity, payload in (("judicial", {"tagCode": 341}), ("haraj", {"tagCode": "343"}), ("unknown", {})):
        sqlite_session.add(Auction(
            source="setad_clearance_executive_agencies", source_party_id=identity,
            collection_group="executive_agencies", category="clearance", raw_payload=payload,
            source_url="legacy",
        ))
    sqlite_session.commit()
    engine = sqlite_session.get_bind()
    quarantine_sqlite_judicial_haraj(engine)
    quarantine_sqlite_judicial_haraj(engine)
    sqlite_session.expire_all()
    assert set(sqlite_session.scalars(select(Auction.source_party_id))) == {"haraj", "unknown"}
    assert sqlite_session.execute(text("SELECT source_party_id FROM legacy_judicial_haraj")).scalars().all() == ["judicial"]
    assert "tagCode=343" in sqlite_session.scalar(select(Auction.source_url).where(Auction.source_party_id == "haraj"))


def test_retention_deletes_only_expired_and_keeps_future(sqlite_session):
    from app.services.retention import purge_expired
    now = datetime.now(timezone.utc)
    for label, deadline in (("expired", now - timedelta(seconds=1)), ("future", now + timedelta(days=1)), ("unknown", None)):
        sqlite_session.add(Auction(source="setad_main_estate", source_party_id=label,
            collection_group="executive_agencies", category="movable", raw_payload={}, proposal_deadline=deadline))
        sqlite_session.add(Tender(source="setad_tender", source_tender_id=label,
            raw_payload={}, proposal_deadline_at=deadline))
    sqlite_session.commit()
    assert purge_expired(sqlite_session, now) == {"auctions": 1, "tenders": 1}
    sqlite_session.commit()
    assert set(sqlite_session.scalars(select(Auction.source_party_id))) == {"future", "unknown"}
    assert set(sqlite_session.scalars(select(Tender.source_tender_id))) == {"future", "unknown"}

def test_provider_state_codes_collapse_to_published_or_unknown(sqlite_session):
    from app.services.listing_filters import (
        normalize_state,
        state_condition,
        state_filter_options,
    )

    future = datetime.now(timezone.utc) + timedelta(days=30)
    sqlite_session.add_all([
        Auction(
            source="setad_clearance_executive_agencies",
            source_party_id="state-published-code",
            collection_group="executive_agencies",
            category="clearance",
            state="1116",
            proposal_deadline=future,
            raw_payload={"aucState": 1116},
        ),
        Auction(
            source="setad_clearance_executive_agencies",
            source_party_id="state-correction-code",
            collection_group="executive_agencies",
            category="clearance",
            state="CONFIRM_CORRECTION_STEP",
            proposal_deadline=future,
            raw_payload={"aucState": "CONFIRM_CORRECTION_STEP"},
        ),
        Auction(
            source="setad_clearance_executive_agencies",
            source_party_id="state-null",
            collection_group="executive_agencies",
            category="clearance",
            state=None,
            proposal_deadline=future,
            raw_payload={},
        ),
    ])
    sqlite_session.commit()

    published = set(sqlite_session.scalars(
        select(Auction.source_party_id).where(state_condition(Auction.state, "PUBLISHED"))
    ))
    unknown = set(sqlite_session.scalars(
        select(Auction.source_party_id).where(state_condition(Auction.state, "UNKNOWN"))
    ))

    assert "state-published-code" in published
    assert "state-correction-code" not in published
    assert {"state-correction-code", "state-null"}.issubset(unknown)
    assert normalize_state("1116") == "PUBLISHED"
    assert normalize_state("CONFIRM_CORRECTION_STEP") == "UNKNOWN"
    assert normalize_state(None) == "UNKNOWN"
    assert state_filter_options() == ["PUBLISHED", "UNKNOWN"]
