from __future__ import annotations
import logging
from contextlib import asynccontextmanager
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.board_api import router as board_router
from app.raw_cleanup import prune_previous_runs
from app.db.models import Auction, AppSetting, CollectionOperation, IngestionRun, Tender
from app.services.date_normalization import TEHRAN, parse_filter_bound, persian_timestamp
from app.db.session import SessionLocal, get_db, initialize_database
from app.jobs import latest_run_files
from app.services.ingestion import RAW_DIR, import_pages
from app.services.auction_ingestion import (
    AUCTION_CATEGORIES,
    AUCTION_CATEGORIES_BY_GROUP,
    COLLECTION_GROUPS,
    import_auction_pages,
    backfill_clearance_window_dates,
    backfill_document_deadlines,
    resolve_collection_group,
)
from app.auction_category_jobs import category_raw_dir, latest_category_files, partial_category_files
from app.excel_api import ExportProgress, excel_download, router as excel_router, track_excel_export
from app.services.keyword_settings import SETTING_KEY, configured_keywords, validate_keywords
from app.services.keyword_reindex import ensure_keyword_match_index, reindex_keyword_matches
from app.services.listing_filters import (
    announced_today,
    date_range,
    normalize_state,
    state_condition,
    state_filter_options,
)
from app.services.retention import clear_database, deadline_status, future_deadline, purge_expired
from app.services.setad_source_view import (
    CLEARANCE_SOURCES, EAUC_SOURCES, auction_detail_link,
    SetadSourceError,
    build_centralboard_detail_url,
    fetch_notice_view,
    render_unavailable_notice,
)
from app.services.tender_ingestion import RAW_DIR as TENDER_RAW_DIR, SOURCE as TENDER_SOURCE, import_tender_pages
from app.tender_jobs import latest_tender_run_files
from app.tender_api import router as tenders_router
from app.search_api import router as global_search_router

@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    try:
        with SessionLocal() as db:
            repaired = backfill_clearance_window_dates(db)
            if repaired:
                logging.getLogger(__name__).info(
                    "Backfilled announcement/deadline dates for %s existing clearance notices",
                    repaired,
                )
            repaired_documents = backfill_document_deadlines(db)
            if repaired_documents:
                logging.getLogger(__name__).info(
                    "Backfilled document deadlines for %s existing auction notices",
                    repaired_documents,
                )
            reindexed = ensure_keyword_match_index(db)
            if reindexed:
                logging.getLogger(__name__).info(
                    "Reindexed existing keyword matches: %s", reindexed,
                )
    except Exception:
        logging.getLogger(__name__).exception("Initial auction date backfill failed; will retry on next start")

    def sweep():
        with SessionLocal() as db:
            purge_expired(db)
            db.commit()

    try:
        sweep()
    except Exception:
        logging.getLogger(__name__).exception("Initial expired notice cleanup failed; will retry")
    stopped = threading.Event()

    def retention_loop():
        while not stopped.wait(15 * 60):
            try:
                sweep()
            except Exception:
                logging.getLogger(__name__).exception("Expired notice cleanup failed")

    worker = threading.Thread(target=retention_loop, name="setad-retention", daemon=True)
    worker.start()
    try:
        yield
    finally:
        stopped.set()


app = FastAPI(title="SetadScope API", version="0.5.0", lifespan=lifespan)
app.include_router(board_router)
app.include_router(global_search_router)
app.include_router(tenders_router)
app.include_router(excel_router)

ORDER_FIELDS = {
    "source_party_id": Auction.source_party_id,
    "collection_group": Auction.collection_group,
    "category": Auction.category,
    "item_title": Auction.item_title,
    "item_reference_no": Auction.item_reference_no,
    "asset_type": Auction.asset_type,
    "price_type": Auction.price_type,
    "auction_no": Auction.auction_no,
    "auction_reference_no": Auction.auction_reference_no,
    "title": Auction.title,
    "description": Auction.description,
    "matched_keywords": cast(Auction.matched_keywords, String),
    "state": Auction.state,
    "organization": Auction.organization,
    "province": Auction.province,
    "city": Auction.city,
    "base_total_price": Auction.base_total_price,
    "trust_amount": Auction.trust_amount,
    "money_unit": Auction.money_unit,
    "announcement_at": func.coalesce(Auction.site_show_start_at, Auction.publish_start_at),
    "proposal_start": Auction.proposal_start,
    "proposal_deadline": Auction.proposal_deadline,
    "document_deadline": Auction.document_deadline,
    "winner_announce_at": Auction.winner_announce_at,
    "opening_at": Auction.opening_at,
    "source_created_at": Auction.source_created_at,
    "total_volume_m3": Auction.total_volume_m3,
    "first_seen_at": Auction.first_seen_at,
    "updated_at": Auction.updated_at,
}

AuctionCategory = Literal["movable", "immovable", "rental", "minor", "clearance"]

PROGRESS_PREFIX = "PROGRESS_JSON:"
collection_lock = threading.Lock()

COLLECTION_GROUP_LABELS = {
    "executive_agencies": "دستگاه‌های اجرایی",
    "amval_tamliki": "سازمان اموال تملیکی",
}
AUCTION_CATEGORY_LABELS = {
    "movable": "منقول",
    "immovable": "غیرمنقول",
    "rental": "اجاره",
    "minor": "جزئی",
    "clearance": "حراج",
}
GLOBAL_COLLECTION_SOURCES = tuple(
    {
        "kind": "auctions",
        "collection_group": group,
        "category": category,
        "label": (
            f"{AUCTION_CATEGORY_LABELS.get(category, category)} — "
            f"{COLLECTION_GROUP_LABELS.get(group, group)}"
        ),
    }
    for group, categories in AUCTION_CATEGORIES_BY_GROUP.items()
    for category in categories
) + (
    {
        "kind": "tenders",
        "collection_group": None,
        "category": None,
        "label": "مناقصه‌ها",
    },
)


AuctionBatchGroup = Literal["all", "executive_agencies", "amval_tamliki"]


def auction_batch_key(
    group: AuctionBatchGroup, categories: list[AuctionCategory] | None = None,
) -> str:
    selected = tuple(category for category in AUCTION_CATEGORY_LABELS if category in (categories or ()))
    suffix = ",".join(selected) if 0 < len(selected) < len(AUCTION_CATEGORY_LABELS) else "all"
    return f"auction-batch:{group}:{suffix}"


def auction_batch_sources(
    group: AuctionBatchGroup, categories: list[AuctionCategory] | None = None,
) -> tuple[dict, ...]:
    # Preserve category order, including when both owning collections are selected.
    return tuple(
        source
        for category in AUCTION_CATEGORY_LABELS
        if not categories or category in categories
        for source in GLOBAL_COLLECTION_SOURCES
        if source["category"] == category
        and (group == "all" or source["collection_group"] == group)
    )


def collection_state_key(collection_group: str, category: str) -> str:
    return f"auctions:{collection_group}:{category}"


def initial_collection_state(
    kind: str,
    collection_group: str | None = None,
    category: str | None = None,
) -> dict:
    return {
        "kind": kind,
        "collection_group": collection_group,
        "category": category,
        "status": "idle",
        "phase": "idle",
        "retry_at": None,
        "manual_retry_at": None,
        "retry_id": None,
        "resumable": False,
        "resume_page": None,
        "resume_records_saved": 0,
        "message": "هنوز جمع‌آوری جدیدی اجرا نشده است.",
        "started_at": None,
        "finished_at": None,
        "last_updated_at": None,
        "current_page": 0,
        "total_pages": None,
        "pages_completed": 0,
        "records_fetched": 0,
        "records_total": None,
        "records_stored": 0,
        "records_processed": 0,
        "records_skipped": 0,
        "progress_percent": 0,
        "totals": None,
        "error": None,
        "output": None,
    }


def initial_global_collection_state(
    *, kind: str = "global", total_sources: int = len(GLOBAL_COLLECTION_SOURCES),
) -> dict:
    return {
        "kind": kind,
        "status": "idle",
        "phase": "idle",
        "message": "هنوز جمع‌آوری جدیدی اجرا نشده است.",
        "started_at": None,
        "finished_at": None,
        "current_source_index": 0,
        "total_sources": total_sources,
        "completed_sources": 0,
        "successful_sources": 0,
        "failed_sources": [],
        "current_source_key": None,
        "current_source_label": None,
        "current_source_status": "idle",
        "current_progress_percent": 0,
        "progress_percent": 0,
        "overall_progress_percent": 0,
        "current_phase": "idle",
        "current_message": "",
        "retry_at": None,
        "manual_retry_at": None,
        "retry_id": None,
        "retry_collection_group": None,
        "current_resumable": False,
        "current_resume_page": None,
        "current_resume_records_saved": 0,
        "current_pages_completed": 0,
        "current_total_pages": None,
        "current_records_fetched": 0,
        "current_records_processed": 0,
        "error": None,
    }


def global_source_state_key(source: dict) -> str:
    if source["kind"] == "tenders":
        return "tenders"
    return collection_state_key(source["collection_group"], source["category"])


collection_states = {
    "tenders": initial_collection_state("tenders"),
    "global": initial_global_collection_state(),
}
for _group, _categories in AUCTION_CATEGORIES_BY_GROUP.items():
    for _category in _categories:
        _key = collection_state_key(_group, _category)
        collection_states[_key] = initial_collection_state("auctions", _group, _category)


def initial_auction_batch_state(group: AuctionBatchGroup, total_sources: int) -> dict:
    return {
        **initial_global_collection_state(kind="auction_batch", total_sources=total_sources),
        "collection_group": group,
    }


def active_batch_key() -> str | None:
    # Call under collection_lock when reading or reserving a batch.
    return next((key for key, state in collection_states.items() if state["status"] == "running" or state.get("persisting")), None)


def update_collection_state(state_key: str, **values) -> dict:
    with collection_lock:
        collection_state = collection_states[state_key]
        collection_state.update(values)

        batch_key = active_batch_key()
        batch_state = collection_states[batch_key] if batch_key else None
        if (
            batch_state is not None
            and batch_state["current_source_key"] == state_key
        ):
            percent = max(0, min(100, int(collection_state.get("progress_percent", 0) or 0)))
            total_sources = max(int(batch_state.get("total_sources", 1)), 1)
            completed_sources = int(batch_state.get("completed_sources", 0))
            batch_state.update({
                "current_source_status": collection_state.get("status", "collecting"),
                "current_progress_percent": percent,
                "progress_percent": percent,
                "overall_progress_percent": round(
                    (completed_sources + percent / 100) / total_sources * 100
                ),
                "current_phase": collection_state.get("phase", "collecting"),
                "retry_at": collection_state.get("retry_at") if collection_state.get("phase") == "waiting_for_access" else None,
                "manual_retry_at": collection_state.get("manual_retry_at") if collection_state.get("phase") == "waiting_for_access" else None,
                "retry_id": collection_state.get("retry_id") if collection_state.get("phase") == "waiting_for_access" else None,
                "retry_collection_group": collection_state.get("collection_group") if collection_state.get("phase") == "waiting_for_access" else None,
                "current_resumable": bool(collection_state.get("resumable")),
                "current_resume_page": collection_state.get("resume_page"),
                "current_resume_records_saved": collection_state.get("resume_records_saved", 0),
                "current_message": collection_state.get("message", "در حال دریافت اطلاعات..."),
                "current_pages_completed": collection_state.get("pages_completed", 0),
                "current_total_pages": collection_state.get("total_pages"),
                "current_records_fetched": collection_state.get("records_fetched", 0),
                "current_records_processed": collection_state.get("records_processed", 0),
            })
        return dict(collection_state)


quick_processes = {}
retry_signal_paths: dict[str, Path] = {}


def check_stop(state_key):
    with collection_lock:
        batch = collection_states.get(active_batch_key(), {})
        if batch.get("stop_requested") and batch.get("current_source_key") == state_key:
            raise RuntimeError("جمع‌آوری به درخواست کاربر متوقف شد.")


def run_collection_job(
    kind: str,
    collection_group: str | None = None,
    category: str | None = None,
) -> None:
    if kind == "tenders":
        state_key = "tenders"
        group = None
        category = None
    else:
        category = category or "movable"
        group = resolve_collection_group(category, collection_group)
        state_key = collection_state_key(group, category)

    with collection_lock:
        batch_key = active_batch_key()
        operation = dict(collection_states.get(batch_key, {}))
    strategy = operation.get("strategy")
    started_at = datetime.now(timezone.utc).isoformat()
    initial = initial_collection_state(kind, group, category)
    initial.update({
        "status": "collecting",
        "phase": "collecting",
        "message": (
            "در حال دریافت صفحات مزایده‌ها..."
            if kind != "tenders"
            else "در حال اتصال به سامانه مناقصه‌ها و شناسایی تعداد صفحات..."
        ),
        "started_at": started_at,
    })
    update_collection_state(state_key, **initial)

    output_lines: deque[str] = deque(maxlen=100)
    retry_signal_dir = None
    boundary_dir = None
    try:
        project_root = Path(__file__).resolve().parents[2]
        env = os.environ.copy()
        env.pop("SETADSCOPE_SCAN_BOUNDARY", None)
        env.pop("SETADSCOPE_EXECUTIVE_CLEARANCE_SCOPE", None)
        python_paths = [
            str(project_root / "backend"),
            str(project_root / "src"),
            env.get("PYTHONPATH", ""),
        ]
        env["PYTHONPATH"] = os.pathsep.join(value for value in python_paths if value)

        if kind == "tenders":
            module = "setad_scope.collectors.fetch_tenders"
            collector_args = ["--start-page", "1", "--rows", "30", "--delay", "0.7"]
        else:
            module = "setad_scope.collectors.fetch_auction_categories"
            collector_args = [
                "--group", group, "--category", category,
                "--start-page", "0", "--delay", "0.7",
            ]

        raw_dir = None
        date_filter = None
        known_auction_ids = None
        known_tender_ids = None
        if strategy in {"incremental", "recent", "weekly", "custom"}:
            lower = datetime.fromisoformat(operation["publication_from"]) if operation.get("publication_from") else None
            upper = datetime.fromisoformat(operation["publication_to"]) if operation.get("publication_to") else None
            known_ids = None
            if strategy == "incremental":
                with SessionLocal() as session:
                    if kind == "tenders":
                        known_tender_ids = set(session.scalars(select(Tender.source_tender_id).where(
                            Tender.source == TENDER_SOURCE,
                        )))
                    else:
                        scope = (Auction.collection_group == group, Auction.category == category)
                        known_auction_ids = {
                            (source, party_id)
                            for source, party_id in session.execute(
                                select(Auction.source, Auction.source_party_id).where(*scope)
                            )
                        }
                known_ids = known_tender_ids if kind == "tenders" else known_auction_ids
            boundary_config = {"lower": lower.isoformat() if lower else None}
            if known_ids:
                boundary_dir = tempfile.TemporaryDirectory(prefix="setad-boundary-")
                known_path = Path(boundary_dir.name) / "known.json"
                known_path.write_text(json.dumps(list(known_ids)), encoding="utf-8")
                boundary_config["known_file"] = str(known_path)
            env["SETADSCOPE_SCAN_BOUNDARY"] = json.dumps(boundary_config)

            def publication_matches(value):
                if lower is None and upper is None:
                    return True
                if value is None or (upper is not None and value > upper):
                    return False
                if lower is None:
                    return True
                return value > lower if strategy == "incremental" else value >= lower

            date_filter = publication_matches

            base_dir = TENDER_RAW_DIR if kind == "tenders" else category_raw_dir(group, category)
            raw_dir = base_dir / "updates"
            collector_args.extend(["--raw-dir", str(raw_dir)])

        if (kind == "auctions" and category == "clearance"
                and batch_key == "quick:golestan" and operation.get("collection_province") == "گلستان"):
            env["SETADSCOPE_EXECUTIVE_CLEARANCE_SCOPE"] = "golestan"
            raw_dir = category_raw_dir(group, category) / "golestan"
            collector_args.extend(["--raw-dir", str(raw_dir)])

        if strategy and kind == "auctions":
            collector_args.append("--fresh")

        if kind == "auctions" and category == "clearance":
            retry_signal_dir = tempfile.TemporaryDirectory(prefix="setad-retry-")
            signal_path = Path(retry_signal_dir.name) / "retry"
            env["SETADSCOPE_RETRY_SIGNAL"] = str(signal_path)
            with collection_lock:
                retry_signal_paths[state_key] = signal_path

        process = subprocess.Popen(
            [sys.executable, "-u", "-m", module, *collector_args],
            cwd=project_root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        partial_manifest = None
        failure_message = None
        with collection_lock:
            quick_processes[state_key] = process
            batch = collection_states.get(active_batch_key(), {})
            if batch.get("stop_requested") and batch.get("current_source_key") == state_key:
                process.terminate()
        if process.stdout is not None:
            for raw_line in process.stdout:
                line = raw_line.rstrip()
                if not line:
                    continue
                output_lines.append(line)
                if line.startswith("PARTIAL_MANIFEST:"):
                    partial_manifest = line.removeprefix("PARTIAL_MANIFEST:")
                elif line.startswith("FETCH FAILED:"):
                    failure_message = line.removeprefix("FETCH FAILED:").strip()
                elif line.startswith(PROGRESS_PREFIX):
                    try:
                        progress = json.loads(line[len(PROGRESS_PREFIX):])
                    except json.JSONDecodeError:
                        continue
                    update_collection_state(
                        state_key,
                        status="collecting",
                        phase=progress.get("phase", "collecting"),
                        retry_at=progress.get("retry_at"),
                        manual_retry_at=progress.get("manual_retry_at"),
                        retry_id=progress.get("retry_id"),
                        resumable=bool(progress.get("resumable", False)),
                        resume_page=progress.get("resume_page"),
                        resume_records_saved=int(progress.get("resume_records_saved", 0) or 0),
                        message=progress.get("message", "در حال دریافت اطلاعات..."),
                        current_page=progress.get("current_page", 0),
                        total_pages=progress.get("total_pages"),
                        pages_completed=progress.get("pages_completed", 0),
                        records_fetched=progress.get("records_fetched", 0),
                        records_total=progress.get("records_total"),
                        progress_percent=min(int(progress.get("progress_percent", 0)), 85),
                    )

        return_code = process.wait()
        check_stop(state_key)
        output = "\n".join(output_lines)[-5000:]
        incomplete = return_code != 0
        reason = failure_message or f"{state_key} collector exited with code {return_code}"
        if incomplete and (strategy in {"incremental", "recent", "weekly", "custom"} or not (
            kind == "auctions" and category == "clearance" and partial_manifest
        )):
            raise RuntimeError(failure_message or output or reason)

        with collection_lock:
            fetch_state = dict(collection_states[state_key])
        update_collection_state(
            state_key,
            status="importing",
            phase="importing",
            message=(
                "دریافت صفحه متوقف شد. در حال ذخیره صفحات دریافت‌شده..."
                if incomplete else "دریافت صفحات تمام شد. در حال ذخیره در PostgreSQL..."
            ),
            progress_percent=85,
            output=output,
        )

        if kind == "tenders":
            files = latest_tender_run_files(raw_dir or TENDER_RAW_DIR)
        elif incomplete:
            files = (partial_category_files(category, group, partial_manifest, raw_dir) if raw_dir
                     else partial_category_files(category, group, partial_manifest))
        else:
            files = (latest_category_files(category, raw_dir=raw_dir, collection_group=group) if raw_dir
                     else latest_category_files(category, collection_group=group))
        if not files:
            raise RuntimeError("Collector completed but no raw response page files were found.")

        def report_import_progress(progress: dict) -> None:
            check_stop(state_key)
            completed = int(progress.get("pages_completed", 0))
            total = max(int(progress.get("total_pages", 0)), 1)
            percent = 85 + int(15 * completed / total)
            update_collection_state(
                state_key,
                status="importing",
                phase="importing",
                message=f"ذخیره صفحه {completed} از {total} در PostgreSQL...",
                current_page=completed,
                total_pages=total,
                pages_completed=completed,
                records_stored=int(progress.get("stored", 0)),
                records_processed=int(progress.get("fetched", 0)),
                records_skipped=int(
                    progress.get("skipped_missing_id", 0)
                    + progress.get("skipped_invalid_record", 0)
                    + progress.get("skipped_expired", 0)
                ),
                progress_percent=min(percent, 99),
            )

        import_options = {"publication_filter": date_filter} if date_filter is not None else {}
        with SessionLocal() as session:
            if kind == "tenders":
                if known_tender_ids is not None:
                    import_options["known_tender_ids"] = known_tender_ids
                totals = import_tender_pages(session, files, progress_callback=report_import_progress, **import_options)
            else:
                if known_auction_ids is not None:
                    import_options["known_auction_ids"] = known_auction_ids
                totals = import_auction_pages(
                    session, files, category,
                    progress_callback=report_import_progress,
                    collection_group=group,
                    incomplete_reason=reason if incomplete else None,
                    **import_options,
                )

        try:
            totals["raw_files_removed"] = prune_previous_runs(files, partial=incomplete)
        except OSError:
            logging.getLogger(__name__).exception("Raw cleanup failed for %s", state_key)

        records_fetched = int(totals.get("fetched", 0))
        records_stored = int(totals.get("changed", totals.get("stored", 0)))
        records_skipped = max(records_fetched - records_stored, 0)
        update_collection_state(
            state_key,
            status="failed" if incomplete else "completed",
            phase="failed" if incomplete else "completed",
            message=(
                (
                    f"{records_stored} رکورد ذخیره شد. دریافت در صفحه "
                    f"{fetch_state.get('resume_page')} متوقف شد؛ می‌توانی از همان نقطه ادامه بدهی."
                    if fetch_state.get("resumable")
                    else f"{records_stored} رکورد ذخیره شد؛ دریافت کامل نشد. علت: {reason}"
                )
                if incomplete else (
                    f"جمع‌آوری انجام شد؛ تاریخ انتشار {totals['unknown_publication']} آگهی مشخص نبود و قابل انتساب به بازه نبود."
                    if totals.get("unknown_publication") and strategy in {"recent", "weekly", "custom"}
                    else "جمع‌آوری و ذخیره‌سازی با موفقیت انجام شد."
                )
            ),
            error=f"{reason}. {records_stored} رکورد پیش از توقف ذخیره شد." if incomplete else None,
            progress_percent=fetch_state["progress_percent"] if incomplete else 100,
            resumable=bool(fetch_state.get("resumable")) if incomplete else False,
            resume_page=fetch_state.get("resume_page") if incomplete else None,
            resume_records_saved=int(fetch_state.get("resume_records_saved", 0) or 0) if incomplete else 0,
            **({
                key: fetch_state[key]
                for key in ("current_page", "total_pages", "pages_completed")
            } if incomplete else {}),
            pages_read=fetch_state.get("pages_completed", 0),
            records_fetched=records_fetched,
            records_stored=records_stored,
            records_skipped=records_skipped,
            totals=totals,
            finished_at=datetime.now(timezone.utc).isoformat(),
            output=output,
        )
    except Exception as exc:
        with collection_lock:
            failed_state = dict(collection_states[state_key])
        can_resume = bool(failed_state.get("resumable"))
        resume_page = failed_state.get("resume_page")
        update_collection_state(
            state_key,
            status="failed",
            phase="failed",
            message=(
                f"دریافت در صفحه {resume_page} متوقف شد؛ "
                "صفحات قبلی ذخیره شده‌اند و می‌توانی از همان نقطه ادامه بدهی."
                if can_resume else "اجرای جمع‌آوری با خطا مواجه شد."
            ),
            error=str(exc)[-3000:],
            finished_at=datetime.now(timezone.utc).isoformat(),
            output="\n".join(output_lines)[-5000:],
        )

    finally:
        with collection_lock:
            if quick_processes.get(state_key) is locals().get("process"):
                quick_processes.pop(state_key, None)
            if retry_signal_dir is not None:
                retry_signal_paths.pop(state_key, None)
        if retry_signal_dir is not None:
            retry_signal_dir.cleanup()
        if boundary_dir is not None:
            boundary_dir.cleanup()

def run_global_collection_job() -> None:
    run_collection_batch("global", GLOBAL_COLLECTION_SOURCES)


def run_collection_batch(batch_key: str, sources: tuple[dict, ...]) -> None:
    """Run the reserved batch sequentially, recording failed sources and continuing."""
    with collection_lock:
        initial = dict(collection_states[batch_key])
    operation_id = None
    try:
        if initial.get("record_history"):
            with SessionLocal() as db:
                operation = CollectionOperation(
                    scope=batch_key, strategy=initial["strategy"],
                    started_at=datetime.fromisoformat(initial["started_at"]),
                    status="running",
                    result={"sources": [global_source_state_key(source) for source in sources]},
                )
                db.add(operation)
                db.flush()
                new_id = operation.id
                db.commit()
                operation_id = new_id
        run_batch_sources(batch_key, sources)
    except Exception as exc:
        with collection_lock:
            collection_states[batch_key].update(
                status="failed", phase="failed", message="عملیات جمع‌آوری ناموفق بود.",
                error=str(exc)[-1000:], finished_at=datetime.now(timezone.utc).isoformat(),
            )
    finally:
        if operation_id is None:
            with collection_lock:
                collection_states[batch_key].pop("persisting", None)
        else:
            with collection_lock:
                result = {key: value for key, value in collection_states[batch_key].items()
                          if key not in {"record_history", "persisting"}}
            try:
                with SessionLocal() as db:
                    operation = db.get(CollectionOperation, operation_id)
                    operation.status = result["status"]
                    operation.finished_at = datetime.fromisoformat(result["finished_at"])
                    operation.result = result
                    db.commit()
            except Exception:
                logging.getLogger(__name__).exception("Could not finalize collection operation %s", operation_id)
                with collection_lock:
                    collection_states[batch_key].update(
                        status="failed", phase="failed", message="ثبت نتیجهٔ عملیات ناموفق بود.",
                    )
            finally:
                with collection_lock:
                    collection_states[batch_key].pop("persisting", None)


def run_batch_sources(batch_key: str, sources: tuple[dict, ...]) -> None:
    total_sources = len(sources)
    for index, source in enumerate(sources, start=1):
        state_key = global_source_state_key(source)
        label = source["label"]
        with collection_lock:
            batch_state = collection_states[batch_key]
            if batch_state.get("stop_requested"):
                break
            batch_state.update({
                "phase": "collecting",
                "current_source_index": index,
                "total_sources": total_sources,
                "current_source_key": state_key,
                "current_source_label": label,
                "current_source_status": "collecting",
                "current_progress_percent": 0,
                "progress_percent": 0,
                "overall_progress_percent": round(
                    batch_state["completed_sources"] / max(total_sources, 1) * 100
                ),
                "current_phase": "starting",
                "current_message": f"در حال شروع منبع {index} از {total_sources}: {label}",
                "current_pages_completed": 0,
                "current_total_pages": None,
                "current_records_fetched": 0,
                "current_records_processed": 0,
                "message": f"منبع {index} از {total_sources}: {label}",
            })

        try:
            if source["kind"] == "tenders":
                run_collection_job("tenders")
            else:
                run_collection_job(
                    "auctions",
                    source["collection_group"],
                    source["category"],
                )
        except Exception as exc:
            update_collection_state(
                state_key,
                status="failed",
                phase="failed",
                message="اجرای این منبع با خطا مواجه شد.",
                error=str(exc)[-3000:],
                finished_at=datetime.now(timezone.utc).isoformat(),
            )

        with collection_lock:
            batch_state = collection_states[batch_key]
            source_state = collection_states[state_key]
            succeeded = source_state.get("status") == "completed"
            completed_sources = index
            successful_sources = int(batch_state.get("successful_sources", 0))
            failed_sources = list(batch_state.get("failed_sources", []))

            if succeeded:
                successful_sources += 1
                current_message = f"{label} با موفقیت بروزرسانی شد."
            else:
                failed_sources.append({
                    "key": state_key,
                    "label": label,
                    "error": (
                        source_state.get("error")
                        or source_state.get("message")
                        or "اجرای منبع ناموفق بود."
                    ),
                })
                current_message = (
                    f"{label} ناموفق بود؛ اجرای منابع بعدی ادامه پیدا می‌کند."
                )

            current_percent = (
                100
                if succeeded
                else max(0, min(100, int(source_state.get("progress_percent", 0) or 0)))
            )
            result = {
                "key": state_key, "label": label, "status": source_state["status"],
                "started_at": source_state.get("started_at"),
                "finished_at": source_state.get("finished_at"),
                "fetched": source_state.get("records_fetched", 0),
                "processed": source_state.get("records_processed", 0),
                "stored": source_state.get("records_stored", 0),
                "error": source_state.get("error"),
            }
            batch_state.setdefault("source_results", []).append(result)
            batch_state.update({
                "records_fetched": batch_state.get("records_fetched", 0) + result["fetched"],
                "records_processed": batch_state.get("records_processed", 0) + result["processed"],
                "records_stored": batch_state.get("records_stored", 0) + result["stored"],
                "pages_read": batch_state.get("pages_read", 0) + source_state.get("pages_read", 0),
                "completed_sources": completed_sources,
                "successful_sources": successful_sources,
                "failed_sources": failed_sources,
                "current_source_status": source_state.get("status", "failed"),
                "current_progress_percent": current_percent,
                "progress_percent": current_percent,
                "overall_progress_percent": round(completed_sources / max(total_sources, 1) * 100),
                "current_phase": source_state.get("phase", "failed" if not succeeded else "completed"),
                "current_message": current_message,
                "current_pages_completed": source_state.get("pages_completed", 0),
                "current_total_pages": source_state.get("total_pages"),
                "current_records_fetched": 0,
                "current_records_processed": 0,
                "message": (
                    f"منبع {index} از {total_sources} تمام شد؛ "
                    f"{successful_sources} منبع با موفقیت بروزرسانی شده‌اند."
                ),
            })

    with collection_lock:
        batch_state = collection_states[batch_key]
        if batch_state.get("stop_requested"):
            batch_state.update(status="cancelled", phase="cancelled", message="عملیات متوقف شد.",
                               current_source_key=None, finished_at=datetime.now(timezone.utc).isoformat())
            return
        failed_count = len(batch_state["failed_sources"])
        successful_count = int(batch_state["successful_sources"])
        final_status = "completed_with_errors" if failed_count else "completed"
        if batch_state.get("record_history") and failed_count and not successful_count:
            final_status = "failed"
        final_message = (
            f"جمع‌آوری پایان یافت. {successful_count} از {total_sources} منبع به‌روزرسانی شد."
            if failed_count
            else f"تمام {total_sources} منبع با موفقیت به‌روزرسانی شد."
        )
        batch_state.update({
            "status": final_status,
            "phase": "completed",
            "current_source_index": total_sources,
            "current_source_key": None,
            "current_source_label": "تمام منابع",
            "current_source_status": final_status,
            "current_progress_percent": 100,
            "progress_percent": 100,
            "overall_progress_percent": 100,
            "current_phase": "completed",
            "current_message": final_message,
            "message": final_message,
            "finished_at": datetime.now(timezone.utc).isoformat(),
        })


def excel_safe(value):
    """Prevent untrusted Setad strings being interpreted as spreadsheet formulas."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def auction_to_dict(a: Auction) -> dict:
    return {
        "id": a.id,
        "source": a.source,
        "source_party_id": a.source_party_id,
        "collection_group": a.collection_group,
        "category": a.category,
        "has_keyword_match": a.has_keyword_match,
        "item_title": a.item_title,
        "item_reference_no": a.item_reference_no,
        "asset_type": a.asset_type,
        "price_type": a.price_type,
        "rent_duration_months": a.rent_duration_months,
        "rent_duration_days": a.rent_duration_days,
        "auction_id": a.auction_id,
        "auction_no": a.auction_no,
        "auction_reference_no": a.auction_reference_no,
        "title": a.title,
        "description": a.description,
        "organization": a.organization,
        "province": a.province,
        "city": a.city,
        "state": normalize_state(a.state),
        "proposal_start": a.proposal_start,
        "proposal_deadline": a.proposal_deadline,
        "document_deadline": a.document_deadline,
        "announcement_at": a.site_show_start_at or a.publish_start_at,
        "site_show_start_at": a.site_show_start_at,
        "site_show_end_at": a.site_show_end_at,
        "publish_start_at": a.publish_start_at,
        "publish_finish_at": a.publish_finish_at,
        "winner_announce_at": a.winner_announce_at,
        "opened_at": a.opened_at,
        "opening_at": a.opening_at,
        "last_modify_at": a.last_modify_at,
        "source_created_at": a.source_created_at,
        "trust_opened_at": a.trust_opened_at,
        "base_total_price": a.base_total_price,
        "trust_amount": a.trust_amount,
        "total_volume_m3": a.total_volume_m3,
        "money_unit": a.money_unit,
        "matched_keywords": a.matched_keywords,
        "source_url": a.source_url,
        "first_seen_at": a.first_seen_at,
        "updated_at": a.updated_at,
    }


def filtered_query(
    status: str,
    search: str | None,
    province: str | None = None,
    city: str | None = None,
    state: str | None = None,
    announcement_from: str | None = None,
    announcement_to: str | None = None,
    deadline_from: str | None = None,
    deadline_to: str | None = None,
    price_min: Decimal | None = None,
    price_max: Decimal | None = None,
    category: str = "movable",
    matched_only: bool = True,
    collection_group: str = "all",
    categories: list[AuctionCategory] | None = None,
    today_only: bool = False,
):
    query = select(Auction).where(*_auction_group_scope(category, collection_group, categories))
    if matched_only:
        query = query.where(Auction.has_keyword_match.is_(True))
    now = datetime.now(timezone.utc)
    announcement_date = func.coalesce(Auction.site_show_start_at, Auction.publish_start_at)

    # Legacy status parameters cannot expose expired or undated records.
    query = query.where(Auction.proposal_deadline > now)
    if status == "archive":
        query = query.where(False)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.where(
            or_(
                Auction.title.ilike(term),
                Auction.description.ilike(term),
                Auction.organization.ilike(term),
                Auction.city.ilike(term),
                Auction.province.ilike(term),
                Auction.auction_no.ilike(term),
                Auction.item_title.ilike(term),
                Auction.item_reference_no.ilike(term),
                Auction.asset_type.ilike(term),
            )
        )
    if province:
        query = query.where(Auction.province == province)
    if city:
        query = query.where(Auction.city == city)
    if state:
        query = query.where(state_condition(Auction.state, state))

    query = query.where(
        *date_range(announcement_date, "announcement", announcement_from, announcement_to),
        *date_range(Auction.proposal_deadline, "deadline", deadline_from, deadline_to),
    )
    if today_only:
        query = query.where(*announced_today(announcement_date))
    if price_min is not None and price_max is not None and price_min > price_max:
        raise HTTPException(status_code=422, detail="price_min cannot exceed price_max")
    if price_min is not None:
        query = query.where(Auction.base_total_price >= price_min)
    if price_max is not None:
        query = query.where(Auction.base_total_price <= price_max)
    return query


def _auction_group_scope(
    category: str, collection_group: str, categories: list[AuctionCategory] | None = None,
):
    if category == "all" or categories:
        conditions = [Auction.category.in_(categories)] if categories else []
        if collection_group in ("executive_agencies", "amval_tamliki"):
            conditions.append(Auction.collection_group == collection_group)
        elif collection_group != "all":
            conditions.append(Auction.collection_group == collection_group)
        return conditions

    if collection_group == "all":
        return [Auction.category == category]
    try:
        resolve_collection_group(category, collection_group)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return [Auction.category == category, Auction.collection_group == collection_group]


def auction_archive_stats(
    db: Session,
    category: str,
    collection_group: str = "all",
    categories: list[AuctionCategory] | None = None,
) -> dict[str, int]:
    scope = [*_auction_group_scope(category, collection_group, categories), future_deadline(Auction.proposal_deadline)]
    total = db.scalar(select(func.count(Auction.id)).where(*scope)) or 0
    matched_total = db.scalar(
        select(func.count(Auction.id)).where(*scope, Auction.has_keyword_match.is_(True))
    ) or 0
    golestan_total = db.scalar(
        select(func.count(Auction.id)).where(*scope, Auction.province == "گلستان")
    ) or 0
    provinces = db.scalar(
        select(func.count(func.distinct(Auction.province))).where(*scope, Auction.province.is_not(None))
    ) or 0
    cities = db.scalar(
        select(func.count(func.distinct(Auction.city))).where(*scope, Auction.city.is_not(None))
    ) or 0
    organizations = db.scalar(
        select(func.count(func.distinct(Auction.organization))).where(*scope, Auction.organization.is_not(None))
    ) or 0
    published = db.scalar(
        select(func.count(Auction.id)).where(*scope, state_condition(Auction.state, "PUBLISHED"))
    ) or 0
    return {
        "total": total,
        "matched_total": matched_total,
        "province_count": provinces,
        "golestan_total": golestan_total,
        "city_count": cities,
        "organization_count": organizations,
        "published_count": published,
    }


def auction_filter_options(
    db: Session,
    category: str,
    collection_group: str = "all",
    categories: list[AuctionCategory] | None = None,
) -> dict[str, list]:
    scope = [*_auction_group_scope(category, collection_group, categories), future_deadline(Auction.proposal_deadline)]
    provinces = db.scalars(
        select(Auction.province)
        .where(*scope, Auction.province.is_not(None))
        .distinct()
        .order_by(Auction.province)
    ).all()
    city_rows = db.execute(
        select(Auction.city, Auction.province)
        .where(*scope, Auction.city.is_not(None), Auction.province.is_not(None))
        .distinct()
        .order_by(Auction.province, Auction.city)
    ).all()
    states = state_filter_options()
    return {
        "provinces": list(provinces),
        "cities": [{"city": city, "province": province} for city, province in city_rows],
        "states": list(states),
        "collection_groups": [
            {"value": "executive_agencies", "label": "دستگاه‌های اجرایی"},
            {"value": "amval_tamliki", "label": "سازمان جمع‌آوری و فروش اموال تملیکی"},
        ],
    }


class DatabaseCleanupPayload(BaseModel):
    confirmed: bool = False


@app.post("/api/settings/database/cleanup")
def cleanup_database(payload: DatabaseCleanupPayload, db: Session = Depends(get_db)):
    if not payload.confirmed:
        raise HTTPException(422, "پاک‌سازی پایگاه داده نیاز به تأیید دارد.")
    with collection_lock:
        if active_batch_key() or any(state.get("status") in {"collecting", "importing", "waiting_for_access", "resuming"} for state in collection_states.values()):
            raise HTTPException(409, "ابتدا عملیات جمع‌آوری را متوقف کنید یا منتظر پایان آن بمانید.")
        removed = clear_database(db)
        db.commit()
        # Reset cached collection results so the UI does not display old run totals.
        collection_states.clear()
        collection_states.update(tenders=initial_collection_state("tenders"), global_=initial_global_collection_state())
        collection_states["global"] = collection_states.pop("global_")
        for group, categories in AUCTION_CATEGORIES_BY_GROUP.items():
            for category in categories:
                collection_states[collection_state_key(group, category)] = initial_collection_state("auctions", group, category)
    return {"removed": removed, "total": sum(removed.values())}


class KeywordSettingsPayload(BaseModel):
    keywords: list[str]


@app.get("/api/settings/keywords")
def get_keyword_settings(db: Session = Depends(get_db)):
    return {"keywords": list(configured_keywords(db))}


@app.put("/api/settings/keywords")
def put_keyword_settings(payload: KeywordSettingsPayload, db: Session = Depends(get_db)):
    try:
        words = validate_keywords(payload.keywords)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    setting = db.get(AppSetting, SETTING_KEY)
    if setting is None:
        setting = AppSetting(key=SETTING_KEY, value={"keywords": words})
        db.add(setting)
    else:
        setting.value = {"keywords": words}
    reindex_keyword_matches(db, tuple(words))
    db.commit()
    return {"keywords": words}


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(select(1)).scalar_one()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok", "database": "ok"}


def latest_successful_collection_at(
    db: Session,
    run_kind: str,
    category: str | None,
    collection_group: str | None = None,
) -> datetime | None:
    query = select(IngestionRun.finished_at).where(
        IngestionRun.kind == run_kind,
        IngestionRun.status == "success",
        IngestionRun.finished_at.is_not(None),
    )
    if category is None:
        query = query.where(IngestionRun.category.is_(None))
    else:
        query = query.where(IngestionRun.category == category)
    if collection_group is None:
        query = query.where(IngestionRun.collection_group.is_(None))
    else:
        query = query.where(IngestionRun.collection_group == collection_group)
    return db.scalar(query.order_by(IngestionRun.finished_at.desc()).limit(1))


def collection_status_response(
    state_key: str,
    run_kind: str,
    category: str | None,
    db: Session,
    collection_group: str | None = None,
) -> dict:
    with collection_lock:
        state = dict(collection_states[state_key])
    last_updated = latest_successful_collection_at(db, run_kind, category, collection_group)
    state["last_updated_at"] = last_updated.isoformat() if last_updated else None
    return state


Scope = Literal["global", "full", "auctions", "tenders", "clearance", "targeted"]


def section_sources(section: str) -> tuple[dict, ...]:
    if section in {"global", "full"}:
        return GLOBAL_COLLECTION_SOURCES
    if section == "tenders":
        return tuple(source for source in GLOBAL_COLLECTION_SOURCES if source["kind"] == "tenders")
    if section == "clearance":
        return auction_batch_sources("all", ["clearance"])
    return auction_batch_sources("all")


def operation_status(db: Session, key: str, source_count: int) -> dict:
    with collection_lock:
        state = dict(collection_states.get(key, initial_global_collection_state(
            kind="global" if key == "global" else "auction_batch", total_sources=source_count,
        )))
    if state.pop("persisting", False) and state["status"] != "running":
        state.update(status="running", message="در حال ثبت نتیجهٔ عملیات...")
    state.pop("record_history", None)
    state["last_updated_at"] = db.scalar(select(func.max(CollectionOperation.finished_at)).where(
        CollectionOperation.scope == key, CollectionOperation.status == "completed",
    ))
    return state


@app.get("/api/collection/global/status")
def get_global_collection_status(db: Session = Depends(get_db)):
    return operation_status(db, "global", len(GLOBAL_COLLECTION_SOURCES))


class CollectionOptions(BaseModel):
    strategy: Literal["incremental", "recent", "weekly", "full", "custom"] = "incremental"
    date_from: str | None = None
    date_to: str | None = None
    confirmed: bool = False


def start_operation(background_tasks: BackgroundTasks, scope: str, options: CollectionOptions | None = None) -> dict:
    options = options or CollectionOptions()
    strategy = "full" if scope == "full" else options.strategy
    lower = upper = None
    if strategy in {"recent", "weekly"}:
        upper = datetime.now(timezone.utc)
        lower = upper - timedelta(days=7) if strategy == "weekly" else upper - timedelta(hours=24)
    elif strategy == "custom":
        lower = parse_filter_bound(options.date_from)
        upper = parse_filter_bound(options.date_to, end_of_day=True)
        if lower is None or upper is None or lower > upper:
            raise HTTPException(422, "ابتدا و انتهای بازه را به ترتیب وارد کنید.")
    sources = section_sources(scope)
    key = scope if scope in {"global", "full"} else f"section:{scope}"
    initial = initial_global_collection_state(
        kind="global" if scope == "global" else "auction_batch", total_sources=len(sources),
    )
    initial.update(strategy=strategy, record_history=True, persisting=True,
                   publication_from=lower.isoformat() if lower else None,
                   publication_to=upper.isoformat() if upper else None)
    response = reserve_collection_batch(key, initial, include_tenders=True)
    if scope == "global":
        background_tasks.add_task(run_global_collection_job)
    else:
        background_tasks.add_task(run_collection_batch, key, sources)
    return response


@app.post("/api/collection/global/run", status_code=202)
def start_global_collection(background_tasks: BackgroundTasks):
    return start_operation(background_tasks, "global")


@app.get("/api/collection/operations/{scope}/status")
def get_operation_status(scope: Scope, db: Session = Depends(get_db)):
    if scope == "targeted":
        return {
            "status": "unavailable", "last_updated_at": None,
            "message": "دریافت بازه‌ای هنوز برای منابع ستاد تأیید نشده است.",
        }
    key = scope if scope in {"global", "full"} else f"section:{scope}"
    return operation_status(db, key, len(section_sources(scope)))


@app.post("/api/collection/operations/{scope}/run", status_code=202)
def start_collection_operation(
    scope: Scope, background_tasks: BackgroundTasks, options: CollectionOptions | None = None,
):
    if scope == "targeted":
        raise HTTPException(422, "دریافت بازه‌ای برای منابع ستاد تأیید نشده است.")
    if scope == "full" and not (options and options.confirmed):
        raise HTTPException(422, "شروع اسکن کامل نیاز به تأیید دارد.")
    return start_operation(background_tasks, scope, options)


@app.post("/api/collection/operations/{scope}/stop")
def stop_collection_operation(scope: Scope):
    if scope == "targeted":
        raise HTTPException(422, "دریافت بازه‌ای برای منابع ستاد تأیید نشده است.")
    batch_key = scope if scope in {"global", "full"} else f"section:{scope}"
    return stop_collection_batch(batch_key)


def stop_collection_batch(batch_key: str):
    with collection_lock:
        state = collection_states.get(batch_key)
        if state is None or state.get("status") != "running":
            raise HTTPException(409, "این عملیات فعال نیست یا قبلاً پایان یافته است.")
        state["stop_requested"] = True
        state["message"] = "درخواست توقف ثبت شد؛ منبع جاری متوقف می‌شود."
        process = quick_processes.get(state.get("current_source_key"))
        if process and process.poll() is None:
            process.terminate()
        return dict(state)


@app.get("/api/collection/operations/history")
def collection_operation_history(
    limit: Annotated[int, Query(ge=1, le=100)] = 25, db: Session = Depends(get_db),
):
    operations = db.scalars(select(CollectionOperation).order_by(CollectionOperation.id.desc()).limit(limit))
    return [{
        "scope": operation.scope, "strategy": operation.strategy, "started_at": operation.started_at,
        "finished_at": operation.finished_at, "status": operation.status, "result": operation.result,
    } for operation in operations]


def reserve_collection_batch(batch_key: str, initial: dict, *, include_tenders: bool = False) -> dict:
    with collection_lock:
        if active_batch_key():
            raise HTTPException(status_code=409, detail="یک جمع‌آوری گروهی در حال اجراست.")
        if any(
            state["status"] in {"collecting", "importing"}
            for key, state in collection_states.items()
            if key.startswith("auctions:") or (include_tenders and key == "tenders")
        ):
            raise HTTPException(status_code=409, detail="یکی از منابع این عملیات در حال جمع‌آوری است.")
        initial.update({
            "status": "running",
            "phase": "starting",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "message": "در حال آماده‌سازی جمع‌آوری...",
        })
        collection_states[batch_key] = initial
        return dict(initial)


QuickKind = Literal[
    "auctions", "tenders_recent", "auctions_weekly", "tenders_weekly",
    "tenders", "auctions_golestan", "keywords", "daily", "weekly", "golestan",
]


class QuickScope(BaseModel):
    notice_types: list[Literal["auction", "tender"]] = Field(default_factory=lambda: ["auction", "tender"], min_length=1, max_length=2)
    categories: list[AuctionCategory] = Field(min_length=1, max_length=5)
    collection_group: AuctionBatchGroup = "all"


@app.post("/api/quick/{kind}/run", status_code=202)
def start_quick(kind: QuickKind, background_tasks: BackgroundTasks, scope: QuickScope | None = None):
    section = {
        "tenders_recent": "tenders",
        "auctions_weekly": "auctions",
        "tenders_weekly": "tenders",
        "auctions_golestan": "auctions",
        "keywords": "global",
    }.get(kind, kind)
    combined = kind in {"daily", "weekly", "golestan"}
    if scope is not None and section != "auctions" and not combined:
        raise HTTPException(422, "محدودهٔ مزایده فقط برای گزارش‌های مزایده قابل انتخاب است.")
    if combined:
        selection = scope or QuickScope(categories=list(AUCTION_CATEGORY_LABELS))
        sources = ()
        if "auction" in selection.notice_types:
            sources += auction_batch_sources(selection.collection_group, selection.categories)
        if "tender" in selection.notice_types:
            sources += section_sources("tenders")
    else:
        sources = auction_batch_sources(scope.collection_group, scope.categories) if scope else section_sources(section)
    if not sources:
        raise HTTPException(422, "برای محدودهٔ انتخابی منبعی وجود ندارد.")
    key = f"quick:{kind}"
    initial = initial_global_collection_state(total_sources=len(sources))
    initial["strategy"] = "full"
    if kind == "golestan" and any(source["kind"] == "auctions" and source.get("category") == "clearance" for source in sources):
        initial["collection_province"] = "گلستان"
    if kind in {"auctions", "tenders_recent", "auctions_weekly", "tenders_weekly", "daily", "weekly"}:
        weekly = kind == "weekly" or kind.endswith("_weekly")
        now = datetime.now(timezone.utc)
        initial.update(
            strategy="weekly" if weekly else "recent",
            publication_from=(now - timedelta(hours=168 if weekly else 24)).isoformat(),
            publication_to=now.isoformat(),
        )
    state = reserve_collection_batch(key, initial, include_tenders=any(source["kind"] == "tenders" for source in sources))
    background_tasks.add_task(run_collection_batch, key, sources)
    return state


@app.get("/api/quick/{kind}/status")
def quick_status(kind: QuickKind):
    with collection_lock:
        return dict(collection_states.get(f"quick:{kind}", {"status": "idle"}))


@app.post("/api/quick/{kind}/stop")
def stop_quick(kind: QuickKind, started_at: str):
    with collection_lock:
        batch = collection_states.get(f"quick:{kind}", {})
        if batch.get("started_at") != started_at:
            raise HTTPException(409, "این اجرا دیگر فعال نیست.")
        if batch["status"] == "running":
            batch["stop_requested"] = True
            process = quick_processes.get(batch.get("current_source_key"))
            if process and process.poll() is None:
                process.terminate()
        return dict(batch)


@app.get("/api/collection/{kind}/status")
def get_collection_status(
    kind: Literal["auctions", "tenders"],
    db: Session = Depends(get_db),
):
    if kind == "tenders":
        return collection_status_response("tenders", "tenders", None, db)
    group = "executive_agencies"
    category = "movable"
    return collection_status_response(
        collection_state_key(group, category), "auctions", category, db, group,
    )


@app.post("/api/collection/{kind}/run", status_code=202)
def start_collection(
    kind: Literal["auctions", "tenders"],
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    if kind == "auctions":
        return start_auction_category_collection(
            "movable", background_tasks, db, collection_group="executive_agencies",
        )

    state_key = "tenders"
    with collection_lock:
        if active_batch_key() in ("global", "quick:tenders"):
            raise HTTPException(status_code=409, detail="A global collection is already running.")
        state = collection_states[state_key]
        if state["status"] in {"collecting", "importing"}:
            raise HTTPException(status_code=409, detail="A tenders collection job is already running.")
        collection_states[state_key] = initial_collection_state("tenders")
        collection_states[state_key].update({
            "status": "collecting",
            "phase": "collecting",
            "message": "در حال آماده‌سازی جمع‌آوری اطلاعات...",
            "started_at": datetime.now(timezone.utc).isoformat(),
        })
        response_state = dict(collection_states[state_key])
    last_updated = latest_successful_collection_at(db, "tenders", None, None)
    response_state["last_updated_at"] = last_updated.isoformat() if last_updated else None
    background_tasks.add_task(run_collection_job, "tenders")
    return response_state


@app.get("/api/collection/auctions/all/status")
def get_auction_batch_status(
    collection_group: AuctionBatchGroup = "all",
    db: Session = Depends(get_db),
    categories: Annotated[list[AuctionCategory] | None, Query()] = None,
):
    sources = auction_batch_sources(collection_group, categories)
    batch_key = auction_batch_key(collection_group, categories)
    with collection_lock:
        stored_state = collection_states.get(batch_key)
        state = dict(stored_state) if stored_state else initial_auction_batch_state(collection_group, len(sources))
    last_updated = db.scalar(
        select(func.max(IngestionRun.finished_at)).where(
            IngestionRun.kind == "auctions",
            IngestionRun.status == "success",
            or_(*(
                (IngestionRun.collection_group == source["collection_group"])
                & (IngestionRun.category == source["category"])
                for source in sources
            )),
        )
    )
    state["last_updated_at"] = last_updated.isoformat() if last_updated else None
    return state


@app.post("/api/collection/auctions/all/run", status_code=202)
def start_auction_batch(
    background_tasks: BackgroundTasks,
    collection_group: AuctionBatchGroup = "all",
    categories: Annotated[list[AuctionCategory] | None, Query()] = None,
    strategy: Annotated[Literal["incremental"] | None, Body(embed=True)] = None,
):
    sources = auction_batch_sources(collection_group, categories)
    batch_key = auction_batch_key(collection_group, categories)
    initial = initial_auction_batch_state(collection_group, len(sources))
    if strategy:
        initial["strategy"] = strategy
    response = reserve_collection_batch(batch_key, initial)
    background_tasks.add_task(run_collection_batch, batch_key, sources)
    return response


@app.post("/api/collection/auctions/all/stop")
def stop_auction_batch(
    collection_group: AuctionBatchGroup = "all",
    categories: Annotated[list[AuctionCategory] | None, Query()] = None,
):
    return stop_collection_batch(auction_batch_key(collection_group, categories))


# Clearance is a category available in both owning collections. It defaults
# to executive_agencies; pass amval_tamliki for the separately scoped feed.
@app.get("/api/collection/auctions/{category}/status")
def get_auction_category_status(
    category: Literal["movable", "immovable", "rental", "minor", "clearance"],
    collection_group: Literal["executive_agencies", "amval_tamliki"] | None = None,
    db: Session = Depends(get_db),
):
    try:
        group = resolve_collection_group(category, collection_group)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    state_key = collection_state_key(group, category)
    return collection_status_response(state_key, "auctions", category, db, group)


@app.post("/api/collection/auctions/{category}/run", status_code=202)
def start_auction_category_collection(
    category: Literal["movable", "immovable", "rental", "minor", "clearance"],
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    collection_group: Literal["executive_agencies", "amval_tamliki"] | None = None,
):
    try:
        group = resolve_collection_group(category, collection_group)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    state_key = collection_state_key(group, category)
    with collection_lock:
        if active_batch_key():
            raise HTTPException(status_code=409, detail="یک جمع‌آوری گروهی در حال اجراست.")
        state = collection_states[state_key]
        if state["status"] in {"collecting", "importing"}:
            raise HTTPException(
                status_code=409,
                detail=f"A {group}/{category} collection job is already running.",
            )
        collection_states[state_key] = initial_collection_state("auctions", group, category)
        collection_states[state_key].update({
            "status": "collecting",
            "phase": "collecting",
            "message": "در حال آماده‌سازی جمع‌آوری اطلاعات...",
            "started_at": datetime.now(timezone.utc).isoformat(),
        })
        response_state = dict(collection_states[state_key])

    last_updated = latest_successful_collection_at(db, "auctions", category, group)
    response_state["last_updated_at"] = last_updated.isoformat() if last_updated else None
    background_tasks.add_task(run_collection_job, "auctions", group, category)
    return response_state


@app.post("/api/collection/auctions/clearance/retry", status_code=202)
def request_clearance_retry(
    retry_id: str,
    collection_group: Literal["executive_agencies", "amval_tamliki"] = "executive_agencies",
):
    """Request an immediate probe while an owner-specific clearance feed is waiting."""
    state_key = collection_state_key(collection_group, "clearance")
    with collection_lock:
        state = collection_states[state_key]
        signal = retry_signal_paths.get(state_key)
        now = time.time()
        if (
            state.get("status") != "collecting"
            or state.get("phase") != "waiting_for_access"
            or state.get("retry_id") != retry_id
            or not signal
            or not (now < (state.get("retry_at") or 0))
        ):
            raise HTTPException(
                status_code=409,
                detail="این نوبت انتظار به پایان رسیده یا بررسی خودکار آغاز شده است.",
            )
        signal.write_text(retry_id, encoding="utf-8")
        return {"accepted": True}


@app.get("/api/collection/auctions/history")
def get_auction_collection_history(
    collection_group: Literal["all", "executive_agencies", "amval_tamliki"] = "all",
    category: Literal["movable", "immovable", "rental", "minor", "clearance"] | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    if collection_group != "all" and category is not None:
        try:
            resolve_collection_group(category, collection_group)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    query = select(IngestionRun).where(IngestionRun.kind == "auctions")
    if collection_group != "all":
        query = query.where(IngestionRun.collection_group == collection_group)
    if category is not None:
        query = query.where(IngestionRun.category == category)
    runs = db.scalars(
        query.order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc()).limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": run.id,
                "collection_group": run.collection_group,
                "category": run.category,
                "status": run.status,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "fetched": run.fetched,
                "matched": run.matched,
                "stored": run.stored,
                "error": run.error,
            }
            for run in runs
        ],
        "limit": limit,
        "total": len(runs),
    }


@app.get("/api/collection/status")
def get_auction_collection_status(db: Session = Depends(get_db)):
    group = "executive_agencies"
    category = "movable"
    return collection_status_response(
        collection_state_key(group, category), "auctions", category, db, group,
    )


@app.post("/api/collection/run", status_code=202)
def start_auction_collection(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return start_auction_category_collection(
        "movable", background_tasks, db, collection_group="executive_agencies",
    )


@app.get("/api/auctions")
def get_auctions(
    search: str | None = None,
    category: AuctionCategory | Literal["all"] = "movable",
    categories: list[AuctionCategory] | None = Query(None),
    collection_group: Literal["all", "executive_agencies", "amval_tamliki"] = "all",
    matched_only: bool = True,
    today_only: bool = False,
    status: Literal["active", "archive", "all"] = "all",
    province: str | None = None,
    city: str | None = None,
    state: str | None = None,
    announcement_from: str | None = None,
    announcement_to: str | None = None,
    deadline_from: str | None = None,
    deadline_to: str | None = None,
    price_min: Decimal | None = Query(None, ge=0),
    price_max: Decimal | None = Query(None, ge=0),
    sort_by: str = Query("proposal_deadline"),
    prioritize_golestan: bool = False,
    sort_dir: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    if sort_by not in ORDER_FIELDS:
        raise HTTPException(status_code=422, detail="Unsupported sort_by column")

    query = filtered_query(
        status, search, province, city, state,
        announcement_from, announcement_to, deadline_from, deadline_to,
        price_min, price_max, category, matched_only, collection_group, categories, today_only,
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    column = ORDER_FIELDS[sort_by]
    ordering = column.asc().nulls_last() if sort_dir == "asc" else column.desc().nulls_last()
    priority = [case((func.trim(Auction.province).ilike("%گلستان%"), 0), else_=1)] if prioritize_golestan else []
    rows = db.scalars(
        query.order_by(*priority, ordering, Auction.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [auction_to_dict(a) for a in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
        "archive_stats": auction_archive_stats(db, category, collection_group, categories),
        "filter_options": auction_filter_options(db, category, collection_group, categories),
    }


@app.get("/api/auctions/export.xlsx")
@app.post("/api/auctions/export.xlsx")
def export_auctions(
    request: Request,
    status: Literal["active", "archive", "all"] = "all",
    search: str | None = None,
    category: AuctionCategory | Literal["all"] = "movable",
    categories: list[AuctionCategory] | None = Query(None),
    collection_group: Literal["all", "executive_agencies", "amval_tamliki"] = "all",
    matched_only: bool = True,
    today_only: bool = False,
    recent_hours: Annotated[int | None, Query(ge=1, le=168)] = None,
    province: str | None = None,
    city: str | None = None,
    state: str | None = None,
    announcement_from: str | None = None,
    announcement_to: str | None = None,
    deadline_from: str | None = None,
    deadline_to: str | None = None,
    price_min: Decimal | None = Query(None, ge=0),
    price_max: Decimal | None = Query(None, ge=0),
    sort_by: str = Query("proposal_deadline"),
    prioritize_golestan: bool = False,
    sort_dir: Literal["asc", "desc"] = "asc",
    selected_ids: list[int] | None = Body(default=None, embed=True),
    progress: ExportProgress | None = Depends(track_excel_export),
    db: Session = Depends(get_db),
):
    if sort_by not in ORDER_FIELDS:
        raise HTTPException(status_code=422, detail="Unsupported sort_by column")
    query = (
        select(Auction).where(Auction.id.in_(set(selected_ids)), future_deadline(Auction.proposal_deadline))
        if selected_ids
        else filtered_query(
            status, search, province, city, state,
            announcement_from, announcement_to, deadline_from, deadline_to,
            price_min, price_max, category, matched_only, collection_group, categories, today_only,
        )
    )
    if recent_hours and not selected_ids:
        now = datetime.now(timezone.utc)
        query = query.where(ORDER_FIELDS["announcement_at"].between(now - timedelta(hours=recent_hours), now))
    column = ORDER_FIELDS[sort_by]
    ordering = column.asc().nulls_last() if sort_dir == "asc" else column.desc().nulls_last()
    priority = [case((func.trim(Auction.province).ilike("%گلستان%"), 0), else_=1)] if prioritize_golestan else []
    query = query.order_by(*priority, ordering, Auction.id.asc())
    headers = [
        "شماره مزایده / حراج", "دسته", "عنوان", "عنوان مورد", "سازمان", "استان", "شهر",
        "تاریخ اعلام در سایت", "مهلت پیشنهاد", "مهلت دریافت اسناد",
        "مبلغ پایه", "مبلغ ودیعه", "تاریخ اعلام برنده", "تاریخ بازگشایی", "لینک منبع", "لینک آگهی",
    ]

    def export_rows():
        for a in db.scalars(query).yield_per(500):
            yield [
                excel_safe(a.auction_no), AUCTION_CATEGORY_LABELS.get(a.category, a.category),
                excel_safe(a.title), excel_safe(a.item_title),
                excel_safe(a.organization), excel_safe(a.province), excel_safe(a.city),
                persian_timestamp(a.site_show_start_at or a.publish_start_at),
                persian_timestamp(a.proposal_deadline),
                persian_timestamp(a.document_deadline),
                a.base_total_price, a.trust_amount,
                persian_timestamp(a.winner_announce_at), persian_timestamp(a.opening_at),
                excel_safe(a.source_url),
                auction_detail_link(request, a.id, a.collection_group, a.source, a.category,
                                    a.auction_id, a.item_reference_no),
            ]

    return excel_download(
        db, query, progress, "setadscope_auctions.xlsx",
        "مزایده‌ها", "SetadScopeAuctions", headers, export_rows,
        widths=[26, 17, 52, 44, 38, 20, 20, 25, 25, 25, 27, 27, 25, 25, 52, 22],
        numeric_columns=(11, 12),
    )


@app.get("/api/auctions/{auction_id}")
def get_auction(auction_id: int, db: Session = Depends(get_db)):
    row = db.get(Auction, auction_id)
    if row is None or deadline_status(row.proposal_deadline) != "active":
        raise HTTPException(status_code=404, detail="Auction listing not found")
    return {**auction_to_dict(row), "raw_payload": row.raw_payload}


@app.get("/api/auctions/{auction_id}/source-view", response_class=HTMLResponse)
def get_auction_source_view(auction_id: int, db: Session = Depends(get_db), notice: str | None = None):
    row = db.get(Auction, auction_id)
    if row is None or deadline_status(row.proposal_deadline) != "active":
        raise HTTPException(status_code=404, detail="Auction listing not found")
    # An old workbook must never open a different listing after a database reset.
    if notice is not None and notice != str(row.auction_id):
        raise HTTPException(status_code=404, detail="Auction listing not found")
    if row.category == "clearance":
        expected_source = CLEARANCE_SOURCES.get(row.collection_group)
        if expected_source is None or row.source != expected_source:
            raise HTTPException(status_code=422, detail="لینک مستقیم این منبع در دسترس نیست.")

        raw_payload = row.raw_payload if isinstance(row.raw_payload, dict) else {}
        base_trade_id = row.item_reference_no or raw_payload.get("partyNumber")
        try:
            target_url = build_centralboard_detail_url(base_trade_id)
        except SetadSourceError as exc:
            raise HTTPException(
                status_code=422,
                detail="شناسه معامله برای ساخت لینک مستقیم معتبر نیست.",
            ) from exc
        return RedirectResponse(
            url=target_url,
            status_code=302,
            headers={"Cache-Control": "no-store"},
        )

    if (
        row.collection_group != "executive_agencies"
        or row.category == "clearance"
        or row.source not in EAUC_SOURCES
        or not row.auction_id
    ):
        raise HTTPException(status_code=422, detail="لینک مستقیم این منبع در دسترس نیست.")

    try:
        content = fetch_notice_view(row.auction_id, row.category)
    except SetadSourceError as exc:
        logging.getLogger(__name__).warning(
            "Setad source-view failed: local_id=%s auction_id=%s auction_no=%s category=%s reason=%s",
            row.id, row.auction_id, row.auction_no, row.category, exc,
        )
        return HTMLResponse(
            content=render_unavailable_notice(row.title, row.auction_no, row.organization, row.description, str(exc)),
            status_code=502,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"},
        )

    return HTMLResponse(
        content=content,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'none'; "
                "base-uri https://eauc.setadiran.ir; "
                "style-src https://eauc.setadiran.ir 'unsafe-inline'; "
                "img-src https://eauc.setadiran.ir data:; "
                "font-src https://eauc.setadiran.ir data:; "
                "script-src 'none'; connect-src 'none'; form-action 'none'; object-src 'none'"
            ),
        },
    )



# Serve the production Vite build when running as a standalone desktop app.
FRONTEND_DIR = Path(
    os.getenv(
        "SETADSCOPE_FRONTEND_DIR",
        str(Path(__file__).resolve().parents[2] / "frontend_dist"),
    )
).expanduser().resolve()


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    if not FRONTEND_DIR.is_dir():
        raise HTTPException(status_code=404, detail="Frontend build is not installed")

    requested_path = (FRONTEND_DIR / full_path).resolve()
    if not requested_path.is_relative_to(FRONTEND_DIR):
        raise HTTPException(status_code=404, detail="File not found")
    if requested_path.is_file():
        return FileResponse(requested_path)

    index_path = FRONTEND_DIR / "index.html"
    if index_path.is_file():
        return FileResponse(index_path)
    raise HTTPException(status_code=404, detail="Frontend entry point not found")
