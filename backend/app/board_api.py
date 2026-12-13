"""Standalone board results and manual refresh."""
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.db.models import BoardSearch
from app.db.session import SessionLocal, get_db
from app.db.upsert import insert_for_session
from app.services.board_search import BoardError, search_keywords
from app.services.keyword_settings import configured_keywords

router = APIRouter(prefix="/api/board", tags=["board"])
LEASE = timedelta(minutes=3)


def now():
    return datetime.now(timezone.utc)


class Superseded(Exception):
    pass


def run_search(run_id, words, progress):
    def publish(snapshot=None, **changes):
        progress.update(changes)
        values = dict(progress=progress, lease_until=now() + LEASE if progress["running"] else None)
        if snapshot is not None:
            values["snapshot"] = snapshot
        with SessionLocal.begin() as db:
            result = db.execute(
                update(BoardSearch).where(BoardSearch.id == 1, BoardSearch.run_id == run_id)
                .values(**values)
            )
            if not result.rowcount:
                raise Superseded

    try:
        try:
            rows = search_keywords(words, publish)
        except BoardError as exc:
            publish(running=False, error=str(exc), finished=now().isoformat())
        except Exception:
            logging.getLogger(__name__).exception("Board refresh failed")
            publish(running=False, error="دریافت اطلاعات برد متوقف شد. اتصال را بررسی کنید.",
                    finished=now().isoformat())
        else:
            finished = now().isoformat()
            publish(snapshot={"items": rows, "updated": finished, "words": list(words)},
                    running=False, finished=finished)
    except Superseded:
        return


@router.post("/refresh", status_code=202)
def refresh(tasks: BackgroundTasks, db: Session = Depends(get_db)):
    words = configured_keywords(db)
    if not words or any(not word.strip() for word in words):
        raise HTTPException(422, "کلیدواژه‌های تنظیمات را بررسی کنید.")
    run_id = uuid4().hex
    started = now()
    progress = dict(running=True, started=started.isoformat(), completed=0,
                    total=len(words), requests=0, found=0)
    values = dict(run_id=run_id, lease_until=started + LEASE, progress=progress)
    statement = insert_for_session(db, BoardSearch).values(id=1, snapshot={}, **values)
    claimed = db.execute(statement.on_conflict_do_update(
        index_elements=[BoardSearch.id], set_=values,
        where=or_(BoardSearch.lease_until.is_(None), BoardSearch.lease_until <= started),
    ).returning(BoardSearch.id)).scalar_one_or_none()
    if claimed is None:
        raise HTTPException(409, "به‌روزرسانی برد در حال اجراست.")
    db.commit()
    tasks.add_task(run_search, run_id, words, progress.copy())
    return progress


@router.get("/status")
def status(db: Session = Depends(get_db)):
    row = db.execute(select(BoardSearch.progress, BoardSearch.lease_until)).first()
    if not row:
        return {"running": False}
    if row.lease_until and row.lease_until <= now():
        return {**row.progress, "running": False, "error": "اجرا قطع شد. دوباره تلاش کنید."}
    return row.progress


@router.get("/results")
def results(db: Session = Depends(get_db)):
    snapshot = db.scalar(select(BoardSearch.snapshot)) or {}
    return {"items": [], **snapshot, "configured": list(configured_keywords(db))}
