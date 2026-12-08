"""
Appointment routes — CRUD with timeline logging and background Google Calendar sync.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy import select, case
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.db.base import User, Lead, Appointment, LeadTimeline
from app.schemas.appointment import AppointmentCreate, AppointmentRead, AppointmentUpdate
from app.api.dependencies import get_current_user
from app.api.lead_access import ensure_can_view_lead
from app.services.ai_sync import trigger_ai_analysis_background

router = APIRouter(prefix="/appointments", tags=["Appointments"])


@router.get("/", response_model=list[AppointmentRead])
async def list_appointments(
    lead_id: int | None = None,
    user_id: int | None = None,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List appointments.

    - On a client's page (lead_id): every appointment with that client, if the user may see the client
      (app.api.lead_access), whoever booked it.
    - Otherwise reps see their own; others see `user_id`'s if given, else their own.

    Order: upcoming ones first, soonest first; then past ones, most recent first.
    """
    query = select(Appointment)
    if lead_id is not None:
        lead = (await db.execute(select(Lead).where(Lead.id == lead_id))).scalar_one_or_none()
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")
        await ensure_can_view_lead(db, lead, current_user)
        query = query.where(Appointment.lead_id == lead_id)
        if user_id is not None and not current_user.is_sales_rep:
            query = query.where(Appointment.user_id == user_id)
    elif current_user.role.value == "sales_rep":
        query = query.where(Appointment.user_id == current_user.id)
    elif user_id is not None:
        query = query.where(Appointment.user_id == user_id)
    else:
        query = query.where(Appointment.user_id == current_user.id)
    if status:
        query = query.where(Appointment.status == status)
    now = datetime.now(timezone.utc)
    is_upcoming = Appointment.end_time >= now
    query = query.order_by(
        case((is_upcoming, 0), else_=1),
        case((is_upcoming, Appointment.start_time), else_=None).asc(),
        Appointment.start_time.desc(),
    )
    result = await db.execute(query)
    return [AppointmentRead.from_orm_appointment(a) for a in result.scalars().all()]


@router.post("/", response_model=AppointmentRead, status_code=status.HTTP_201_CREATED)
async def create_appointment(
    payload: AppointmentCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create appointment, log to timeline, push to Google Calendar in background."""
    lead_result = await db.execute(select(Lead).where(Lead.id == payload.lead_id))
    lead = lead_result.scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if current_user.role.value == "sales_rep" and lead.assigned_rep_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only book appointments for your assigned leads")
    await ensure_can_view_lead(db, lead, current_user)

    appointment = Appointment(
        lead_id=payload.lead_id, user_id=current_user.id, title=payload.title,
        note=payload.note, mode=payload.mode, location=payload.location,
        start_time=payload.start_time, end_time=payload.end_time,
    )
    db.add(appointment)
    await db.flush()

    db.add(LeadTimeline(
        lead_id=payload.lead_id, user_id=current_user.id,
        event_type="appointment_booked",
        event_metadata={
            "appointment_id": appointment.id, "title": appointment.title,
            "mode": appointment.mode.value,
            "start_time": appointment.start_time.isoformat(),
            "end_time": appointment.end_time.isoformat(),
        },
    ))
    await db.commit()
    await db.refresh(appointment)

    if current_user.google_refresh_token:
        from app.services.google_sync import sync_appointment_to_calendar, send_appointment_email_via_gmail
        background_tasks.add_task(sync_appointment_to_calendar, current_user, appointment, "create", lead)
        background_tasks.add_task(send_appointment_email_via_gmail, current_user, lead, appointment, "created")
    background_tasks.add_task(trigger_ai_analysis_background, payload.lead_id)

    return AppointmentRead.from_orm_appointment(appointment)


@router.patch("/{appointment_id}", response_model=AppointmentRead)
async def update_appointment(
    appointment_id: int, payload: AppointmentUpdate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update appointment, log changes to timeline, sync to Google Calendar."""
    result = await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    appointment = result.scalar_one_or_none()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if current_user.role.value == "sales_rep" and appointment.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own appointments")

    new_start = payload.start_time if payload.start_time is not None else appointment.start_time
    new_end = payload.end_time if payload.end_time is not None else appointment.end_time
    new_start_naive = new_start.replace(tzinfo=None) if new_start.tzinfo else new_start
    new_end_naive = new_end.replace(tzinfo=None) if new_end.tzinfo else new_end
    if new_start_naive >= new_end_naive:
        raise HTTPException(status_code=422, detail="end_time must be after start_time")

    update_data = payload.model_dump(exclude_unset=True)
    changes = {}
    for field, value in update_data.items():
        old_val = getattr(appointment, field)
        if old_val != value:
            changes[field] = {"old": str(old_val), "new": str(value)}
        setattr(appointment, field, value)

    if changes:
        db.add(LeadTimeline(
            lead_id=appointment.lead_id, user_id=current_user.id,
            event_type="appointment_updated",
            event_metadata={"appointment_id": appointment.id, "changes": changes},
        ))

    await db.commit()
    await db.refresh(appointment)

    if current_user.google_refresh_token:
        from app.services.google_sync import sync_appointment_to_calendar, send_appointment_email_via_gmail
        lead_res = await db.execute(select(Lead).where(Lead.id == appointment.lead_id))
        lead_obj = lead_res.scalar_one_or_none()
        if appointment.google_event_id:
            background_tasks.add_task(sync_appointment_to_calendar, current_user, appointment, "update", lead_obj)
        if changes and lead_obj:
            background_tasks.add_task(send_appointment_email_via_gmail, current_user, lead_obj, appointment, "updated")
    if changes:
        background_tasks.add_task(trigger_ai_analysis_background, appointment.lead_id)

    return AppointmentRead.from_orm_appointment(appointment)


@router.delete("/{appointment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_appointment(
    appointment_id: int, background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete appointment, log to timeline, remove from Google Calendar."""
    result = await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    appointment = result.scalar_one_or_none()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if current_user.role.value == "sales_rep" and appointment.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only delete your own appointments")

    db.add(LeadTimeline(
        lead_id=appointment.lead_id, user_id=current_user.id,
        event_type="appointment_cancelled",
        event_metadata={"appointment_id": appointment.id, "title": appointment.title},
    ))
    google_event_id = appointment.google_event_id
    owner = current_user
    if appointment.user_id != current_user.id:
        owner_res = await db.execute(select(User).where(User.id == appointment.user_id))
        owner = owner_res.scalar_one_or_none() or current_user

    await db.delete(appointment)
    await db.commit()

    if owner.google_refresh_token and google_event_id:
        from app.services.google_sync import delete_calendar_event
        background_tasks.add_task(delete_calendar_event, owner, google_event_id)
    background_tasks.add_task(trigger_ai_analysis_background, appointment.lead_id)
