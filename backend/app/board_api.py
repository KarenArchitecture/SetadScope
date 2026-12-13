"""Standalone board results and manual refresh."""
import logging
from datetime import datetime, timedelta, timezone
from threading import Timer
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.db.models import BoardSearch
from app.db.session import SessionLocal, get_db
from app.db.upsert import insert_for_session
from app.services.board_search import BoardError, BoardWait, search_keywords
from app.services.keyword_settings import configured_keywords

router = APIRouter(prefix="/api/board", tags=["board"])
LEASE = timedelta(minutes=3)


def now():
    return datetime.now(timezone.utc)


class Superseded(Exception):
    pass


def public_status(progress):
    return {k: v for k, v in progress.items() if k != "checkpoint"}


def run_search(run_id, progress):
    checkpoint = progress["checkpoint"]
    words = progress["words"]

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
            rows = search_keywords(words, publish, checkpoint, progress["requests"])
        except BoardWait as exc:
            attempts = progress.get("attempts", 0) + 1
            delay = max(240 if attempts == 1 else 300, exc.delay)
            timestamp = now().timestamp()
            automatic = attempts <= 3
            publish(running=False, error=str(exc), attempts=attempts, token=run_id,
                    retry_at=timestamp + delay, manual_at=timestamp + exc.delay,
                    automatic=automatic, finished=now().isoformat())
            if automatic:
                timer = Timer(delay, automatic_retry, args=(run_id,))
                timer.daemon = True
                timer.start()
        except Exception as exc:
            if isinstance(exc, Superseded):
                raise
            if isinstance(exc, BoardError):
                message = str(exc)
            else:
                logging.getLogger(__name__).exception("Board refresh failed")
                message = "دریافت اطلاعات برد متوقف شد. اتصال را بررسی کنید."
            publish(running=False, error=message, token=run_id, finished=now().isoformat())
        else:
            finished = now().isoformat()
            progress.pop("checkpoint")
            publish(snapshot={"items": rows, "updated": finished, "words": words},
                    running=False, finished=finished)
    except Superseded:
        return


def claim_resume(db, token):
    row = db.get(BoardSearch, 1)
    started = now()
    if not row or row.run_id != token or "checkpoint" not in row.progress:
        raise HTTPException(409, "وضعیت جست‌وجو تغییر کرده است.")
    progress = dict(row.progress)
    if progress.get("manual_at", 0) > started.timestamp():
        raise HTTPException(409, "زمان انتظار اعلام‌شده توسط ستاد هنوز تمام نشده است.")
    for key in ("token", "retry_at", "manual_at", "automatic", "finished", "error"):
        progress.pop(key, None)
    progress["running"] = True
    new_id = uuid4().hex
    # A manual click and the automatic timer may race. Only one can own the next page.
    result = db.execute(
        update(BoardSearch).where(
            BoardSearch.id == 1, BoardSearch.run_id == token,
            or_(BoardSearch.lease_until.is_(None), BoardSearch.lease_until <= started),
        ).values(run_id=new_id, lease_until=started + LEASE, progress=progress)
        .execution_options(synchronize_session=False)
    )
    if not result.rowcount:
        raise HTTPException(409, "دریافت در حال اجراست.")
    db.commit()
    return new_id, progress


def automatic_retry(token):
    try:
        with SessionLocal() as db:
            run_id, progress = claim_resume(db, token)
    except HTTPException:
        return
    run_search(run_id, progress)


@router.post("/resume", status_code=202)
def resume(token: str, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    run_id, progress = claim_resume(db, token)
    tasks.add_task(run_search, run_id, progress)
    return public_status(progress)


@router.post("/refresh", status_code=202)
def refresh(tasks: BackgroundTasks, db: Session = Depends(get_db)):
    previous = db.scalar(select(BoardSearch.progress))
    if previous and previous.get("manual_at", 0) > now().timestamp():
        raise HTTPException(409, "زمان انتظار تعیین‌شده توسط ستاد هنوز تمام نشده است.")
    words = configured_keywords(db)
    if not words or any(not word.strip() for word in words):
        raise HTTPException(422, "کلیدواژه‌های تنظیمات را بررسی کنید.")
    run_id = uuid4().hex
    started = now()
    progress = dict(running=True, started=started.isoformat(), completed=0,
                    total=len(words), requests=0, found=0, words=list(words),
                    checkpoint={"completed": 0, "page": 0, "unique": {}})
    values = dict(run_id=run_id, lease_until=started + LEASE, progress=progress)
    statement = insert_for_session(db, BoardSearch).values(id=1, snapshot={}, **values)
    claimed = db.execute(statement.on_conflict_do_update(
        index_elements=[BoardSearch.id], set_=values,
        where=or_(BoardSearch.lease_until.is_(None), BoardSearch.lease_until <= started),
    ).returning(BoardSearch.id)).scalar_one_or_none()
    if claimed is None:
        raise HTTPException(409, "به‌روزرسانی برد در حال اجراست.")
    db.commit()
    tasks.add_task(run_search, run_id, progress)
    return public_status(progress)


@router.get("/status")
def status(db: Session = Depends(get_db)):
    row = db.execute(select(BoardSearch.progress, BoardSearch.lease_until, BoardSearch.run_id)).first()
    if not row:
        return {"running": False}
    state = public_status(row.progress)
    state["server_time"] = now().timestamp()
    if row.lease_until and row.lease_until <= now():
        state.update(running=False, error="ارتباط با پردازش قبلی قطع شد.")
        if "checkpoint" in row.progress:
            state["token"] = row.run_id
    return state


@router.get("/results")
def results(db: Session = Depends(get_db)):
    snapshot = db.scalar(select(BoardSearch.snapshot)) or {}
    return {"items": [], **snapshot, "configured": list(configured_keywords(db))}
