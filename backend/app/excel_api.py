"""Shared progress, cancellation and download responses for all Excel exports."""
from dataclasses import dataclass
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select

from app.services.excel_export import build_excel

router = APIRouter(tags=["excel"])
NO_CACHE = {"Cache-Control": "no-store"}


@dataclass(frozen=True)
class ProgressSnapshot:
    phase: str
    processed: int = 0
    total: int | None = None


@dataclass
class ExportProgress:
    cancelled: bool = False
    snapshot: ProgressSnapshot = ProgressSnapshot("counting")


active_exports: dict[UUID, ExportProgress] = {}


async def track_excel_export(export_id: UUID | None = None):
    if export_id is None:
        yield None
        return

    if export_id in active_exports:
        raise HTTPException(status_code=409, detail="This Excel export is already running")
    progress = ExportProgress()
    active_exports[export_id] = progress
    try:
        yield progress
    finally:
        del active_exports[export_id]


@router.get("/api/excel/progress/{export_id}")
async def excel_progress(export_id: UUID, response: Response):
    response.headers.update(NO_CACHE)
    progress = active_exports.get(export_id)
    return progress.snapshot if progress else None


@router.delete("/api/excel/progress/{export_id}")
async def cancel_excel(export_id: UUID):
    progress = active_exports.get(export_id)
    if progress:
        progress.cancelled = True
    return {"ok": True}


def excel_download(
    db, query, progress: ExportProgress | None, filename: str,
    sheet_name, table_name, headers, rows, *, widths, numeric_columns=(), row_count=None,
):
    def count_snapshot():
        # Count and export the same rows even if a collection updates the archive.
        if db.get_bind().dialect.name == "sqlite":
            # sqlite3's legacy transaction mode does not BEGIN on SELECT.
            # Explicitly start a read transaction so counting and writing share
            # one snapshot, even when a collector commits in the meantime.
            connection = db.connection()
            if not connection.connection.driver_connection.in_transaction:
                connection.exec_driver_sql("BEGIN")
        else:
            db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        return db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0

    def tracked_rows():
        # Board results are already materialized and scoped to the requested batch.
        total = count_snapshot() if row_count is None else row_count
        progress.snapshot = ProgressSnapshot("writing", total=total)
        processed = 0
        for row in rows():
            if progress.cancelled:
                raise HTTPException(409, "خروجی لغو شد.")
            yield row
            processed += 1
            progress.snapshot = ProgressSnapshot("writing", processed, total)
        progress.snapshot = ProgressSnapshot("finalizing", processed, processed)

    data = build_excel(
        sheet_name, table_name, headers, tracked_rows() if progress else rows(),
        widths, numeric_columns,
    )
    return Response(
        data.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={**NO_CACHE, "Content-Disposition": f"attachment; filename={filename}"},
    )
