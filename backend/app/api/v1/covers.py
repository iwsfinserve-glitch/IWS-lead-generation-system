"""
Leave cover endpoints (IWS call, 10 December 2026).

- GET  /covers/options        who the current user may mark as away, and who may cover
- GET  /covers?active_only=   covers the current user may see
- GET  /covers/preview        what would move: open tasks (all go) and upcoming meetings until the return
                              date (only the ticked ones go; IWS answer, 14 Dec 2026: the RM decides)
- POST /covers                start a cover: the away RM's clients and open tasks move to the colleague
                              until return_date, plus the appointments listed in appointment_ids
- POST /covers/{id}/end       end early: the clients go back now

Who may start one
- An RM, for themselves, handing to a colleague with the same manager.
- A manager, for someone in their team, handing to someone else in the team or to themselves.
- Admin and Back Office, for any RM, handing to any RM or manager.
Ending early: whoever started it, the away RM, the covering RM, the away RM's manager, admin, Back Office.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.cover import RepCover
from app.models.enums import UserRole
from app.models.user import User
from app.services.cover import appointments_during, end_cover, open_tasks, start_cover, today_ist

router = APIRouter(prefix="/covers", tags=["Leave cover"])

MAX_DAYS = 366


class CoverCreate(BaseModel):
    away_user_id: int
    cover_user_id: int
    return_date: date
    reason: str | None = Field(None, max_length=300)
    appointment_ids: list[int] = Field(default_factory=list, max_length=500)


def _office_wide(user: User) -> bool:
    return user.role in (UserRole.admin, UserRole.back_office)


async def _choices(db: AsyncSession, user: User) -> tuple[list[User], list[User]]:
    """(people the user may mark as away, people who may cover)."""
    if _office_wide(user):
        away = (await db.execute(select(User).where(User.role == UserRole.sales_rep).order_by(User.name))).scalars().all()
        cover = (await db.execute(select(User).where(User.role.in_((UserRole.sales_rep, UserRole.manager))).order_by(User.name))).scalars().all()
        return list(away), list(cover)
    if user.role == UserRole.manager:
        team = (await db.execute(select(User).where(User.manager_id == user.id, User.role == UserRole.sales_rep)
                                 .order_by(User.name))).scalars().all()
        return list(team), [*team, user]
    if user.role == UserRole.sales_rep:
        colleagues = []
        if user.manager_id:
            colleagues = (await db.execute(select(User).where(User.manager_id == user.manager_id, User.role == UserRole.sales_rep,
                                                              User.id != user.id).order_by(User.name))).scalars().all()
        return [user], list(colleagues)
    return [], []


def _row(c: RepCover, names: dict[int, str]) -> dict:
    return {
        "id": c.id, "status": c.status, "reason": c.reason,
        "away_user_id": c.away_user_id, "away_name": names.get(c.away_user_id),
        "cover_user_id": c.cover_user_id, "cover_name": names.get(c.cover_user_id),
        "created_by_name": names.get(c.created_by_id), "ended_by_name": names.get(c.ended_by_id) if c.ended_by_id else None,
        "return_date": c.return_date.isoformat(), "created_at": c.created_at.isoformat(),
        "ended_at": c.ended_at.isoformat() if c.ended_at else None, "clients": len(c.leads),
        "tasks": sum(1 for i in c.items if i.kind == "task"),
        "appointments": sum(1 for i in c.items if i.kind == "appointment"),
    }


async def _names(db: AsyncSession, covers: list[RepCover]) -> dict[int, str]:
    ids = {i for c in covers for i in (c.away_user_id, c.cover_user_id, c.created_by_id, c.ended_by_id) if i}
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.name).where(User.id.in_(ids)))).all())


async def _may_see(db: AsyncSession, user: User, c: RepCover) -> bool:
    if _office_wide(user) or user.id in (c.away_user_id, c.cover_user_id, c.created_by_id):
        return True
    if user.role == UserRole.manager:
        away = await db.get(User, c.away_user_id)
        return bool(away and away.manager_id == user.id)
    return False


@router.get("/options")
async def cover_options(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    away, cover = await _choices(db, current_user)
    person = lambda u: {"id": u.id, "name": u.name, "role": u.role.value}
    return {"away": [person(u) for u in away], "cover": [person(u) for u in cover],
            "earliest_return": (today_ist() + timedelta(days=1)).isoformat(),
            "latest_return": (today_ist() + timedelta(days=MAX_DAYS)).isoformat()}


@router.get("/preview")
async def cover_preview(away_user_id: int, return_date: date, db: AsyncSession = Depends(get_db),
                        current_user: User = Depends(get_current_user)):
    away_choices, _ = await _choices(db, current_user)
    away = next((u for u in away_choices if u.id == away_user_id), None)
    if not away:
        raise HTTPException(status_code=403, detail="You cannot arrange cover for this person")
    meetings = await appointments_during(db, away.id, return_date)
    return {
        "open_tasks": len(await open_tasks(db, away.id)),
        "appointments": [{"id": a.id, "title": a.title, "start_time": a.start_time.isoformat(),
                          "client": a.lead.name if a.lead else None} for a in meetings],
    }


@router.get("")
async def list_covers(active_only: bool = Query(False), db: AsyncSession = Depends(get_db),
                      current_user: User = Depends(get_current_user)):
    q = select(RepCover).order_by(RepCover.status.asc(), RepCover.return_date.asc(), RepCover.id.desc()).limit(200)
    if active_only:
        q = q.where(RepCover.status == "active")
    if not _office_wide(current_user):
        mine = [RepCover.away_user_id == current_user.id, RepCover.cover_user_id == current_user.id,
                RepCover.created_by_id == current_user.id]
        if current_user.role == UserRole.manager:
            team = select(User.id).where(User.manager_id == current_user.id)
            mine.append(RepCover.away_user_id.in_(team))
        q = q.where(or_(*mine))
    covers = list((await db.execute(q)).scalars())
    names = await _names(db, covers)
    return [_row(c, names) for c in covers]


@router.post("", status_code=201)
async def create_cover(payload: CoverCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    away_choices, cover_choices = await _choices(db, current_user)
    away = next((u for u in away_choices if u.id == payload.away_user_id), None)
    cover = next((u for u in cover_choices if u.id == payload.cover_user_id), None)
    if not away:
        raise HTTPException(status_code=403, detail="You cannot arrange cover for this person")
    if not cover:
        raise HTTPException(status_code=403, detail="This person cannot cover: choose a colleague from the same team")
    if away.id == cover.id:
        raise HTTPException(status_code=400, detail="Choose someone else to cover")
    if not (today_ist() < payload.return_date <= today_ist() + timedelta(days=MAX_DAYS)):
        raise HTTPException(status_code=400, detail="The return date must be after today and within a year")

    active = (await db.execute(select(RepCover).where(RepCover.status == "active", or_(
        RepCover.away_user_id.in_((away.id, cover.id)), RepCover.cover_user_id == away.id)))).scalars().all()
    for c in active:
        if c.away_user_id == away.id:
            raise HTTPException(status_code=409, detail=f"{away.name} is already on leave cover until {c.return_date.isoformat()}")
        if c.away_user_id == cover.id:
            raise HTTPException(status_code=409, detail=f"{cover.name} is on leave themselves")
        if c.cover_user_id == away.id:
            raise HTTPException(status_code=409, detail=f"{away.name} is covering for someone else: end that cover first")

    record = await start_cover(db, away=away, cover=cover, return_date=payload.return_date, reason=payload.reason,
                               by=current_user, appointment_ids=payload.appointment_ids)
    return _row(record, await _names(db, [record]))


@router.post("/{cover_id}/end")
async def end_cover_early(cover_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    record = await db.get(RepCover, cover_id)
    if not record or not await _may_see(db, current_user, record):
        raise HTTPException(status_code=404, detail="Leave cover not found")
    if record.status != "active":
        raise HTTPException(status_code=400, detail="This leave cover has already ended")
    back, stayed, tasks_back, meetings_back = await end_cover(db, record, by=current_user)
    await db.refresh(record)
    return {**_row(record, await _names(db, [record])), "given_back": back, "left_with_others": stayed,
            "tasks_given_back": tasks_back, "meetings_given_back": meetings_back}
