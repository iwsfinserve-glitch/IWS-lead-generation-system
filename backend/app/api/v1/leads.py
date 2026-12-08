"""
Lead routes — CRUD with RBAC filtering and automatic timeline logging.

Additional routes (SEO workflow):
    POST /public/web-lead        — public intake for SEO/website form submissions
    PATCH /{lead_id}/claim       — atomic race-condition-safe lead claiming
"""

import csv
import io
import openpyxl
from datetime import datetime
import difflib
from typing import Union

from fastapi import APIRouter, Depends, HTTPException, Header, Query, status, BackgroundTasks, UploadFile, File
from sqlalchemy import select, or_, and_, update, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.db.base import User, Lead, LeadSource, LeadTimeline
from app.models.enums import LeadStatus
from app.schemas.lead import (
    LeadCreate, LeadRead, LeadUpdate, LeadPage,
    LeadTimelineCreate, LeadTimelineRead, LeadTimelineUpdate,
    WebLeadCreate, ReraLeadIngest, ReraIngestResponse
)
from app.schemas.bulk_lead import (
    BulkAssignPayload, BulkAssignResponse,
    BulkImportResponse,
    BulkDeletePayload, BulkDeleteResponse
)
from app.api.dependencies import get_current_user, require_roles
from app.api.helpers import get_lead_or_404, _get_lead_or_404
from app.api.lead_access import ensure_can_view_lead, limit_to_visible
from app.services.ai_sync import trigger_ai_analysis_background
from app.services.notification_service import create_notification, notify_sales_reps_and_managers
from app.core.config import settings

router = APIRouter(prefix="/leads", tags=["Leads"])


async def _check_lead_read_access(db: AsyncSession, lead: Lead, user: User) -> None:
    """Who may open a lead is decided in app.api.lead_access (own, team and unassigned leads)."""
    await ensure_can_view_lead(db, lead, user)


def _check_lead_write_access(lead: Lead, user: User) -> None:
    """Sales reps can only update or add notes to their own assigned leads."""
    if user.role.value == "sales_rep":
        if lead.assigned_rep_id != user.id:
            raise HTTPException(
                status_code=403, detail="You can only modify your assigned leads"
            )


# Sources whose leads must say more about where they came from (e.g. who referred them).
SOURCES_NEEDING_DETAIL = {"referral", "other"}


async def _check_source_detail(db: AsyncSession, source_id: int | None, detail: str | None) -> None:
    if not source_id:
        return
    source = (await db.execute(select(LeadSource).where(LeadSource.id == source_id))).scalar_one_or_none()
    if source and source.name.strip().lower() in SOURCES_NEEDING_DETAIL and not (detail and detail.strip()):
        what = "who referred them" if source.name.strip().lower() == "referral" else "where the lead came from"
        raise HTTPException(status_code=422, detail=f"Please add details for the '{source.name}' source: {what}.")


def _filtered_leads_query(
    *,
    status_filter: LeadStatus | None = None,
    statuses: list[LeadStatus] | None = None,
    source_id: int | None = None,
    assigned_rep_id: int | None = None,
    unassigned_only: bool = False,
    search: str | None = None,
):
    """Lead query with the list filters applied (shared by GET / and GET /page)."""
    query = select(Lead).outerjoin(LeadSource, Lead.source_id == LeadSource.id)
    if status_filter:
        query = query.where(Lead.status == status_filter)
    if statuses:
        query = query.where(Lead.status.in_(statuses))
    if source_id:
        query = query.where(Lead.source_id == source_id)
    if unassigned_only:
        query = query.where(Lead.assigned_rep_id.is_(None))
    elif assigned_rep_id:
        query = query.where(Lead.assigned_rep_id == assigned_rep_id)
    if search:
        # Every word typed must match somewhere (name, email, phone, profession or source), in any order,
        # so "Anna Vanita" finds "Anna Maria Vanita" and "Vanita, Anna". Searching the whole phrase as one
        # string failed whenever a middle name, extra space or different word order was involved.
        for term in search.split()[:8]:
            pattern = f"%{term}%"
            query = query.where(
                or_(
                    Lead.name.ilike(pattern),
                    Lead.email.ilike(pattern),
                    Lead.phone_number.ilike(pattern),
                    Lead.profession.ilike(pattern),
                    LeadSource.name.ilike(pattern),
                )
            )
    return query


def _parse_statuses(statuses: str | None) -> list[LeadStatus] | None:
    if not statuses:
        return None
    try:
        return [LeadStatus(s.strip()) for s in statuses.split(",") if s.strip()]
    except ValueError:
        raise HTTPException(status_code=422, detail="Unknown lead status in 'statuses'")


@router.get("/", response_model=list[LeadRead])
async def list_leads(
    status_filter: LeadStatus | None = Query(None, alias="status"),
    source_id: int | None = None,
    assigned_rep_id: int | None = None,
    search: str | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=20000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List leads with optional filters."""
    query = _filtered_leads_query(status_filter=status_filter, source_id=source_id,
                                  assigned_rep_id=assigned_rep_id, search=search)
    query = limit_to_visible(query, current_user)
    query = query.order_by(Lead.created_at.desc()).offset(skip).limit(limit)
    result = await db.execute(query)
    leads = result.scalars().all()
    return [LeadRead.from_orm_lead(l) for l in leads]


@router.get("/page", response_model=LeadPage)
async def list_leads_page(
    status_filter: LeadStatus | None = Query(None, alias="status"),
    statuses: str | None = Query(None, description="Comma-separated statuses, e.g. in_progress,potential"),
    source_id: int | None = None,
    assigned_rep_id: int | None = None,
    unassigned_only: bool = False,
    search: str | None = None,
    sort: str = Query("name", pattern=r"^(name|created)$"),
    skip: int = Query(0, ge=0),
    limit: int = Query(15, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """One page of leads plus the total that match, for the Lead Database page.

    Replaces loading every lead into the browser (limit=20000) and filtering there. Filters, sorting and
    paging all happen in the database; only `limit` (max 100) leads are returned.
    """
    query = _filtered_leads_query(
        status_filter=status_filter, statuses=_parse_statuses(statuses), source_id=source_id,
        assigned_rep_id=assigned_rep_id, unassigned_only=unassigned_only, search=search,
    )
    query = limit_to_visible(query, current_user)
    total = (await db.execute(select(func.count()).select_from(query.with_only_columns(Lead.id).subquery()))).scalar_one()
    order = (func.lower(Lead.name).asc(), Lead.id.asc()) if sort == "name" else (Lead.created_at.desc(), Lead.id.desc())
    rows = (await db.execute(query.order_by(*order).offset(skip).limit(limit))).scalars().all()
    return LeadPage(items=[LeadRead.from_orm_lead(l) for l in rows], total=total, skip=skip, limit=limit)



@router.get("/summary")
async def get_leads_summary(
    assigned_rep_id: int | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return optimized status counts without loading full lead objects."""
    query = select(
        Lead.status,
        func.count(Lead.id).label("count"),
    )
    if assigned_rep_id:
        query = query.where(Lead.assigned_rep_id == assigned_rep_id)
    query = limit_to_visible(query, current_user).group_by(Lead.status)

    result = await db.execute(query)
    counts = {row.status.value: row.count for row in result.all()}

    total = sum(counts.values())
    return {
        "total": total,
        "unassigned": counts.get("unassigned", 0),
        "in_progress": counts.get("in_progress", 0),
        "potential": counts.get("potential", 0),
        "non_potential": counts.get("non_potential", 0),
        "converted_to_investor": counts.get("converted_to_investor", 0),
        "existing_investor": counts.get("existing_investor", 0),
    }


def build_duplicate_condition(name: str, email: str, phone: str):
    """Returns a SQLAlchemy condition that checks if any 2 of (name, email, phone) match."""
    conditions = []
    
    n_val = (name or "").strip().lower()
    e_val = (email or "").strip().lower()
    p_val = (phone or "").strip()
    
    if n_val and e_val:
        conditions.append(and_(func.lower(Lead.name) == n_val, func.lower(Lead.email) == e_val))
    if n_val and p_val:
        conditions.append(and_(func.lower(Lead.name) == n_val, Lead.phone_number == p_val))
    if e_val and p_val:
        conditions.append(and_(func.lower(Lead.email) == e_val, Lead.phone_number == p_val))
        
    if conditions:
        return or_(*conditions)
    return None

def _duplicate_message(existing: Lead, user: User) -> str:
    """Who already has this person as a lead, in words safe to show anyone who can add leads."""
    if existing.assigned_rep_id is None:
        return "This person is already a lead, not yet assigned to anyone. Find them in the unassigned leads to claim them."
    if existing.assigned_rep_id == user.id:
        return "This person is already one of your leads."
    owner = existing.assigned_rep.name if existing.assigned_rep else "another executive"
    return f"This person is already a lead, assigned to {owner}."


@router.post("/", response_model=LeadRead, status_code=status.HTTP_201_CREATED)
async def create_lead(
    payload: LeadCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "manager", "sales_rep", "back_office")),
):
    """Create a new lead and log it to the timeline."""
    if payload.source_id:
        src = await db.execute(select(LeadSource).where(LeadSource.id == payload.source_id))
        if not src.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Source not found")
    if payload.source_detail is not None:
        payload.source_detail = payload.source_detail.strip() or None
    await _check_source_detail(db, payload.source_id, payload.source_detail)

    dup_cond = build_duplicate_condition(payload.name, payload.email, payload.phone_number)
    if dup_cond is not None:
        duplicate = (await db.execute(select(Lead).where(dup_cond).limit(1))).scalar_one_or_none()
        if duplicate:
            # IWS decision B4: say who has the lead, never its details (the person may not be allowed to see it).
            raise HTTPException(status_code=400, detail=_duplicate_message(duplicate, current_user))

    lead_data = payload.model_dump(exclude={"note"})
    if current_user.role.value == "sales_rep":
        if lead_data.get("assigned_rep_id") and lead_data["assigned_rep_id"] != current_user.id:
            raise HTTPException(status_code=403, detail="Sales reps can only assign leads to themselves")
        lead_data["assigned_rep_id"] = current_user.id
        
    if lead_data.get("assigned_rep_id"):
        lead_data["status"] = LeadStatus.in_progress

    lead = Lead(**lead_data)
    db.add(lead)
    await db.flush()

    metadata = {"created_by": current_user.name, "lead_name": lead.name}
    if payload.note and payload.note.strip():
        metadata["note"] = payload.note.strip()

    timeline_entry = LeadTimeline(
        lead_id=lead.id,
        user_id=current_user.id,
        event_type="lead_created",
        event_metadata=metadata,
    )
    db.add(timeline_entry)

    if payload.note and payload.note.strip():
        note_entry = LeadTimeline(
            lead_id=lead.id,
            user_id=current_user.id,
            event_type="note",
            event_metadata={"note": payload.note.strip(), "added_by": current_user.name},
        )
        db.add(note_entry)

    background_tasks.add_task(trigger_ai_analysis_background, lead.id)
    await db.commit()
    await db.refresh(lead)
    return LeadRead.from_orm_lead(lead)


@router.get("/{lead_id}", response_model=LeadRead)
async def get_lead(
    lead_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get a single lead with RBAC check."""
    lead = await _get_lead_or_404(lead_id, db)
    await _check_lead_read_access(db, lead, current_user)
    return LeadRead.from_orm_lead(lead)


@router.patch("/{lead_id}", response_model=LeadRead)
async def update_lead(
    lead_id: int,
    payload: LeadUpdate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a lead. Auto-logs status changes to the timeline.

    Manager/admin assigning an unassigned lead automatically transitions
    its status to 'in_progress'.
    """
    lead = await _get_lead_or_404(lead_id, db)
    await _check_lead_read_access(db, lead, current_user)
    _check_lead_write_access(lead, current_user)

    update_data = payload.model_dump(exclude_unset=True)

    # Sales reps can only change status and last_contact directly.
    # Sensitive contact fields require a LeadUpdateRequest (manager approval).
    RESTRICTED_FIELDS = {"email", "phone_number", "address", "dob", "source_id", "source_detail"}
    if current_user.role.value == "sales_rep":
        blocked = RESTRICTED_FIELDS & set(update_data.keys())
        if blocked:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Sales reps cannot directly update {', '.join(sorted(blocked))}. "
                    "Please submit a Lead Update Request for manager approval."
                ),
            )

    old_status = lead.status

    if "source_detail" in update_data and update_data["source_detail"] is not None:
        update_data["source_detail"] = update_data["source_detail"].strip() or None
    if "source_id" in update_data or "source_detail" in update_data:
        await _check_source_detail(
            db,
            update_data.get("source_id", lead.source_id),
            update_data.get("source_detail", lead.source_detail),
        )

    # Auto-transition: if a manager/admin assigns an unassigned lead, move to in_progress.
    if (
        "assigned_rep_id" in update_data
        and update_data["assigned_rep_id"] is not None
        and lead.status == LeadStatus.unassigned
        and "status" not in update_data
    ):
        update_data["status"] = LeadStatus.in_progress

    for field, value in update_data.items():
        setattr(lead, field, value)

    if "status" in update_data and update_data["status"] != old_status:
        timeline_entry = LeadTimeline(
            lead_id=lead.id,
            user_id=current_user.id,
            event_type="status_change",
            event_metadata={
                "old_status": old_status.value if old_status else None,
                "new_status": update_data["status"].value if hasattr(update_data["status"], "value") else update_data["status"],
                "changed_by": current_user.name,
            },
        )
        db.add(timeline_entry)
        background_tasks.add_task(trigger_ai_analysis_background, lead.id)

    await db.commit()
    await db.refresh(lead)
    return LeadRead.from_orm_lead(lead)


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lead(
    lead_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    """Delete a lead. Admin only."""
    lead = await _get_lead_or_404(lead_id, db)
    await db.delete(lead)
    await db.commit()
    return None


@router.get("/{lead_id}/timeline", response_model=list[LeadTimelineRead])
async def get_lead_timeline(
    lead_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get the full audit timeline for a lead."""
    lead = await _get_lead_or_404(lead_id, db)
    await _check_lead_read_access(db, lead, current_user)

    result = await db.execute(
        select(LeadTimeline)
        .where(LeadTimeline.lead_id == lead_id)
        .order_by(LeadTimeline.created_at.desc())
    )
    entries = result.scalars().all()
    return [LeadTimelineRead.from_orm_timeline(e) for e in entries]


@router.post("/{lead_id}/timeline", response_model=LeadTimelineRead, status_code=status.HTTP_201_CREATED)
async def add_timeline_entry(
    lead_id: int,
    payload: LeadTimelineCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Manually add a note or event to a lead's timeline."""
    lead = await _get_lead_or_404(lead_id, db)
    await _check_lead_read_access(db, lead, current_user)
    _check_lead_write_access(lead, current_user)

    entry = LeadTimeline(
        lead_id=lead_id,
        user_id=current_user.id,
        event_type=payload.event_type,
        event_metadata=payload.event_metadata,
    )
    db.add(entry)
    background_tasks.add_task(trigger_ai_analysis_background, lead_id)
    await db.commit()
    await db.refresh(entry)
    return LeadTimelineRead.from_orm_timeline(entry)


@router.patch("/{lead_id}/timeline/{entry_id}", response_model=LeadTimelineRead)
async def update_timeline_entry(
    lead_id: int,
    entry_id: int,
    payload: LeadTimelineUpdate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update an existing timeline note."""
    lead = await _get_lead_or_404(lead_id, db)
    await _check_lead_read_access(db, lead, current_user)
    _check_lead_write_access(lead, current_user)

    result = await db.execute(
        select(LeadTimeline).where(LeadTimeline.id == entry_id, LeadTimeline.lead_id == lead_id)
    )
    entry = result.scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Timeline entry not found")
        
    if entry.event_type != "note":
        raise HTTPException(status_code=400, detail="Only note entries can be edited")
        
    # Only the author or an admin/manager can edit
    if entry.user_id != current_user.id and current_user.role.value not in ["admin", "manager", "back_office"]:
        raise HTTPException(status_code=403, detail="Not authorized to edit this note")

    # Make a copy of the metadata to update it, as JSON columns may need reassignment
    metadata = dict(entry.event_metadata)
    metadata["note"] = payload.note
    metadata["edited_at"] = datetime.utcnow().isoformat()
    entry.event_metadata = metadata

    background_tasks.add_task(trigger_ai_analysis_background, lead_id)
    await db.commit()
    await db.refresh(entry)
    return LeadTimelineRead.from_orm_timeline(entry)


@router.post("/rollover", status_code=status.HTTP_200_OK)
async def trigger_rollover(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    """Manually trigger the monthly rollover (admin only).

    Converts all 'converted_to_investor' leads to 'existing_investor'
    and logs a status_change timeline entry for each.
    """
    from app.services.rollover import run_monthly_rollover

    count = await run_monthly_rollover(db)
    return {"rolled_over": count}


# ═══════════════════════════════════════════════════════════════════════
# SEO WORKFLOW: Public Intake + Atomic Claiming
# ═══════════════════════════════════════════════════════════════════════

@router.post("/public/web-lead", response_model=LeadRead, status_code=status.HTTP_201_CREATED)
async def public_web_lead(
    payload: WebLeadCreate,
    background_tasks: BackgroundTasks,
    x_api_key: str = Header(..., alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
):
    """Public endpoint for SEO / website contact form submissions.

    Authenticated solely by the X-API-Key header (validated against
    settings.SEO_WEB_API_KEY — no JWT required, no user session).

    The lead is created with status='unassigned' and assigned_rep_id=None
    so any sales rep or manager can claim or assign it. A high-priority
    notification is dispatched to all sales reps and managers immediately.
    """
    # ── Key validation — fail closed ────────────────────────────────────
    if x_api_key != settings.SEO_WEB_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing API key.",
        )

    # ── Resolve or create the SEO lead source ────────────────────────────
    src_result = await db.execute(
        select(LeadSource).where(LeadSource.name == "SEO")
    )
    seo_source = src_result.scalar_one_or_none()
    if seo_source is None:
        seo_source = LeadSource(name="SEO", priority="high")
        db.add(seo_source)
        await db.flush()

    # ── Check for duplicate lead ─────────────────────────────────────────
    dup_cond = build_duplicate_condition(payload.name, payload.email, payload.phone_number)
    if dup_cond is not None:
        duplicate = await db.execute(select(Lead.id).where(dup_cond))
        if duplicate.first():
            raise HTTPException(status_code=400, detail="Duplicate lead detected (matches at least 2 of Name, Email, or Phone)")

    # ── Create the lead ──────────────────────────────────────────────────
    lead = Lead(
        name=payload.name,
        email=payload.email,
        phone_number=payload.phone_number,
        profession=payload.profession,
        address=payload.address,
        source_id=seo_source.id,
        status=LeadStatus.unassigned,
        assigned_rep_id=None,
    )
    db.add(lead)
    await db.flush()

    # ── Timeline: lead_created event ─────────────────────────────────────
    created_meta: dict = {"created_by": "SEO Web Form", "lead_name": lead.name}
    if payload.message and payload.message.strip():
        created_meta["note"] = payload.message.strip()

    db.add(LeadTimeline(
        lead_id=lead.id,
        user_id=None,
        event_type="lead_created",
        event_metadata=created_meta,
    ))

    # ── Timeline: initial note from web form message ─────────────────────
    if payload.message and payload.message.strip():
        db.add(LeadTimeline(
            lead_id=lead.id,
            user_id=None,
            event_type="note",
            event_metadata={"note": payload.message.strip(), "added_by": "SEO Web Form"},
        ))

    # ── High-priority notification to sales reps & managers ──────────────
    await notify_sales_reps_and_managers(
        db,
        title=f"New SEO Lead: {lead.name}",
        message=(
            f"A new high-priority lead from the SEO web form has arrived and is unassigned. "
            f"Name: {lead.name}. Click to view and claim."
        ),
        notification_type="Leads",
        link_type="lead",
        link_id=lead.id,
    )

    # ── Trigger background AI scoring ────────────────────────────────────
    background_tasks.add_task(trigger_ai_analysis_background, lead.id)

    await db.commit()
    await db.refresh(lead)
    return LeadRead.from_orm_lead(lead)


@router.patch("/{lead_id}/claim", response_model=LeadRead)
async def claim_lead(
    lead_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles("sales_rep", "manager")),
):
    """Atomically claim an unassigned lead.

    Uses a conditional UPDATE (WHERE assigned_rep_id IS NULL AND status = 'unassigned')
    so that if two reps click 'Claim' simultaneously, exactly one wins and the other
    receives a 409 Conflict — no double-assignment is possible.

    Sets status to 'in_progress' and assigned_rep_id to the calling user.
    """
    # Atomic conditional update — only succeeds if lead is still unassigned
    result = await db.execute(
        update(Lead)
        .where(
            Lead.id == lead_id,
            Lead.assigned_rep_id.is_(None),
            Lead.status == LeadStatus.unassigned,
        )
        .values(
            assigned_rep_id=current_user.id,
            status=LeadStatus.in_progress,
        )
        .execution_options(synchronize_session=False)
    )

    if result.rowcount == 0:
        # Either lead doesn't exist or was already claimed — check which
        check = await db.execute(select(Lead).where(Lead.id == lead_id))
        if not check.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Lead not found")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This lead has already been claimed or assigned to another representative.",
        )

    # Fetch the freshly updated lead
    lead = await _get_lead_or_404(lead_id, db)

    # Log claim event to timeline
    db.add(LeadTimeline(
        lead_id=lead.id,
        user_id=current_user.id,
        event_type="lead_assigned",
        event_metadata={
            "assigned_to": current_user.name,
            "assigned_to_id": current_user.id,
            "method": "self_claim",
        },
    ))
    db.add(LeadTimeline(
        lead_id=lead.id,
        user_id=current_user.id,
        event_type="status_change",
        event_metadata={
            "old_status": LeadStatus.unassigned.value,
            "new_status": LeadStatus.in_progress.value,
            "changed_by": current_user.name,
        },
    ))

    background_tasks.add_task(trigger_ai_analysis_background, lead.id)
    await db.commit()
    await db.refresh(lead)
    return LeadRead.from_orm_lead(lead)

@router.post("/bulk-import", response_model=BulkImportResponse)
async def bulk_import_leads(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "manager", "back_office")),
):
    """Bulk import leads from CSV or Excel file."""
    content = await file.read()
    filename = file.filename.lower()
    
    rows = []
    if filename.endswith(".csv"):
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
    elif filename.endswith(".xlsx") or filename.endswith(".xls"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        sheet = wb.active
        headers = [cell.value for cell in sheet[1]]
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if any(row):
                rows.append(dict(zip(headers, row)))
    else:
        raise HTTPException(status_code=400, detail="Unsupported file format. Please upload CSV or Excel.")

    imported_count = 0
    skipped_count = 0
    errors = []

    for i, row in enumerate(rows, start=2):
        try:
            data = {str(k).strip().lower(): v for k, v in row.items() if k}
            name = data.get("name")
            if not name:
                skipped_count += 1
                errors.append(f"Row {i}: Missing required field 'name'")
                continue
            
            dob_val = data.get("dob")
            parsed_dob = None
            if dob_val:
                if isinstance(dob_val, datetime):
                    parsed_dob = dob_val.date()
                else:
                    try:
                        parsed_dob = datetime.strptime(str(dob_val).strip(), "%Y-%m-%d").date()
                    except ValueError:
                        pass # Ignore invalid format for now

            source_id = None
            source_name = data.get("source")
            if source_name:
                src_res = await db.execute(select(LeadSource).where(LeadSource.name.ilike(source_name.strip())))
                src = src_res.scalar_one_or_none()
                if not src:
                    src = LeadSource(name=source_name.strip(), priority="medium")
                    db.add(src)
                    await db.flush()
                source_id = src.id

            l_name = str(name).strip()
            l_email = str(data.get("email", "")).strip() or None
            l_phone = str(data.get("phone", data.get("phone no", data.get("phone_number", "")))).strip() or None

            dup_cond = build_duplicate_condition(l_name, l_email, l_phone)
            if dup_cond is not None:
                duplicate = await db.execute(select(Lead.id).where(dup_cond))
                if duplicate.first():
                    skipped_count += 1
                    errors.append(f"Row {i}: Skipped due to duplicate lead (matches at least 2 of Name, Email, or Phone)")
                    continue

            lead = Lead(
                name=l_name,
                email=l_email,
                phone_number=l_phone,
                profession=str(data.get("profession", "")).strip() or None,
                address=str(data.get("address", "")).strip() or None,
                dob=parsed_dob,
                source_id=source_id,
                status=LeadStatus.unassigned,
                assigned_rep_id=None,
            )
            db.add(lead)
            await db.flush()
            
            db.add(LeadTimeline(
                lead_id=lead.id,
                user_id=current_user.id,
                event_type="lead_created",
                event_metadata={"method": "bulk_import", "created_by": current_user.name, "filename": filename},
            ))
            background_tasks.add_task(trigger_ai_analysis_background, lead.id)
            imported_count += 1
        except Exception as e:
            skipped_count += 1
            errors.append(f"Row {i}: {str(e)}")

    await db.commit()
    return BulkImportResponse(imported_count=imported_count, skipped_count=skipped_count, errors=errors)


@router.post("/bulk-assign", response_model=BulkAssignResponse)
async def bulk_assign_leads(
    payload: BulkAssignPayload,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "manager", "back_office")),
):
    """Bulk assign leads to a sales rep. Optionally transfer existing assignments."""
    assigned_count = 0
    transferred_count = 0
    skipped_count = 0

    target_rep_res = await db.execute(select(User).where(User.id == payload.assigned_rep_id, User.role == "sales_rep"))
    target_rep = target_rep_res.scalar_one_or_none()
    if not target_rep:
        raise HTTPException(status_code=400, detail="Target user is not a valid sales representative.")

    for lead_id in payload.lead_ids:
        lead = await _get_lead_or_404(lead_id, db)
        
        if lead.assigned_rep_id == payload.assigned_rep_id:
            skipped_count += 1
            continue

        if lead.assigned_rep_id is not None:
            if not payload.overwrite_existing:
                skipped_count += 1
                continue
            
            old_rep_id = lead.assigned_rep_id
            lead.assigned_rep_id = target_rep.id
            db.add(LeadTimeline(
                lead_id=lead.id,
                user_id=current_user.id,
                event_type="lead_transferred",
                event_metadata={
                    "old_rep_id": old_rep_id,
                    "new_rep_id": target_rep.id,
                    "assigned_to": target_rep.name,
                    "method": "bulk_assign",
                    "changed_by": current_user.name,
                },
            ))
            transferred_count += 1
        else:
            lead.assigned_rep_id = target_rep.id
            old_status = lead.status
            if lead.status == LeadStatus.unassigned:
                lead.status = LeadStatus.in_progress
                db.add(LeadTimeline(
                    lead_id=lead.id,
                    user_id=current_user.id,
                    event_type="status_change",
                    event_metadata={
                        "old_status": old_status.value if old_status else None,
                        "new_status": LeadStatus.in_progress.value,
                        "changed_by": current_user.name,
                    },
                ))
            
            db.add(LeadTimeline(
                lead_id=lead.id,
                user_id=current_user.id,
                event_type="lead_assigned",
                event_metadata={
                    "assigned_to": target_rep.name,
                    "assigned_to_id": target_rep.id,
                    "method": "bulk_assign",
                    "changed_by": current_user.name,
                },
            ))
            assigned_count += 1
            
        background_tasks.add_task(trigger_ai_analysis_background, lead.id)

    await db.commit()
    
    if assigned_count + transferred_count > 0:
        await create_notification(
            db,
            user_id=target_rep.id,
            title="Bulk Leads Assigned",
            message=f"{assigned_count + transferred_count} leads have been assigned to you by {current_user.name}.",
            notification_type="Leads",
            link_type="lead",
            link_id=None,
        )
        await db.commit()

    return BulkAssignResponse(
        assigned_count=assigned_count,
        transferred_count=transferred_count,
        skipped_count=skipped_count
    )

@router.post("/bulk-delete", response_model=BulkDeleteResponse)
async def bulk_delete_leads(
    payload: BulkDeletePayload,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    """Bulk delete leads. Admin only."""
    deleted_count = 0
    for lead_id in payload.lead_ids:
        lead = await _get_lead_or_404(lead_id, db)
        await db.delete(lead)
        deleted_count += 1
    
    await db.commit()
    return BulkDeleteResponse(deleted_count=deleted_count)


# ── RERA Scraper Ingest Workflow ───────────────────────────────────────

def normalize_phone(phone: str | None) -> str | None:
    """Strip spaces, non-digits, and country codes for comparison."""
    if not phone:
        return None
    digits = ''.join(filter(str.isdigit, phone))
    # Keep last 10 digits assuming standard Indian/US numbers
    if len(digits) >= 10:
        return digits[-10:]
    return digits if digits else None

def match_name_patterns(name1: str, name2: str) -> bool:
    """Match exact, initial expansions, or fuzzy string similarity."""
    if not name1 or not name2:
        return False
    n1 = name1.strip().lower()
    n2 = name2.strip().lower()
    if n1 == n2:
        return True
    
    # Check for initial matching e.g. "raju n." vs "raju naik"
    parts1 = n1.replace('.', ' ').split()
    parts2 = n2.replace('.', ' ').split()
    
    if len(parts1) == 2 and len(parts2) == 2:
        # If first names match exactly
        if parts1[0] == parts2[0]:
            # If one is an initial of the other
            if (len(parts1[1]) == 1 and parts2[1].startswith(parts1[1])) or \
               (len(parts2[1]) == 1 and parts1[1].startswith(parts2[1])):
                return True

    # Check fuzzy similarity
    ratio = difflib.SequenceMatcher(None, n1, n2).ratio()
    if ratio >= 0.85:
        return True
        
    return False

async def find_duplicate_lead(db: AsyncSession, incoming_lead: ReraLeadIngest) -> Lead | None:
    """Returns the duplicate Lead object if one exists based on pattern matching rules."""
    inc_phone = normalize_phone(incoming_lead.phone_number)
    inc_email = (incoming_lead.email or "").strip().lower()
    
    # Query all potential leads that might match (broad net)
    # We'll pull recent leads or try to match exactly on email or phone first
    conditions = []
    if inc_email:
        conditions.append(func.lower(Lead.email) == inc_email)
    if inc_phone:
        # Using like to match phone suffixes in db
        conditions.append(Lead.phone_number.like(f"%{inc_phone}"))
    if incoming_lead.name:
        conditions.append(func.lower(Lead.name) == incoming_lead.name.strip().lower())
        # Also grab leads with the same first word of name
        first_name = incoming_lead.name.strip().lower().split()[0] if incoming_lead.name else ""
        if first_name:
            conditions.append(func.lower(Lead.name).like(f"{first_name}%"))
            
    if not conditions:
        return None
        
    # Get potential matches
    query = select(Lead).where(or_(*conditions)).limit(20)
    result = await db.execute(query)
    potential_leads = result.scalars().all()
    
    for db_lead in potential_leads:
        db_phone = normalize_phone(db_lead.phone_number)
        db_email = (db_lead.email or "").strip().lower()
        
        # Exact Email Match
        if inc_email and db_email and inc_email == db_email:
            return db_lead
            
        # Exact Phone Match
        if inc_phone and db_phone and inc_phone == db_phone:
            return db_lead
            
        # Name Pattern Match cross-verified
        name_match = match_name_patterns(incoming_lead.name, db_lead.name)
        if name_match:
            # If name matches and they have same phone/email/dob
            if (inc_phone and db_phone and inc_phone == db_phone) or \
               (inc_email and db_email and inc_email == db_email):
                return db_lead
            
            # If name strongly matches and both are missing contact info but DOB/address match
            if incoming_lead.dob and db_lead.dob and incoming_lead.dob == db_lead.dob:
                return db_lead
                
    return None

@router.post("/public/rera-ingest", response_model=ReraIngestResponse, status_code=status.HTTP_201_CREATED)
@router.post("/rera-ingest", response_model=ReraIngestResponse, status_code=status.HTTP_201_CREATED)
async def rera_scraper_ingest(
    payload: Union[ReraLeadIngest, list[ReraLeadIngest]],
    background_tasks: BackgroundTasks,
    x_api_key: str | None = Header(None, alias="X-API-Key"),
    api_key: str | None = Query(None, alias="api_key"),
    db: AsyncSession = Depends(get_db),
):
    """Secure endpoint for ingesting leads from external scrapers (e.g., RERA).
    
    Supports single payload or array of leads. Performs advanced deduplication
    using name pattern matching and contact cross-verification.
    """
    provided_key = x_api_key or api_key
    
    if not provided_key or provided_key not in [settings.RERA_SCRAPER_API_KEY, settings.SEO_WEB_API_KEY]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing API key."
        )
        
    leads_to_process = payload if isinstance(payload, list) else [payload]
    
    inserted_count = 0
    skipped_count = 0
    inserted_leads = []
    skipped_details = []
    
    # ── Resolve or create the sources dynamically ────────────────────────────
    # Cache sources to avoid hitting db in loop
    sources_cache = {}
    
    for incoming_lead in leads_to_process:
        # Check duplicate
        duplicate_lead = await find_duplicate_lead(db, incoming_lead)
        if duplicate_lead:
            skipped_count += 1
            skipped_details.append({
                "name": incoming_lead.name,
                "reason": f"Matched existing lead ID {duplicate_lead.id} ({duplicate_lead.name})"
            })
            continue
            
        # Get source ID
        source_name = (incoming_lead.source or "RERA Scraper").strip()
        if source_name not in sources_cache:
            src_result = await db.execute(select(LeadSource).where(LeadSource.name == source_name))
            src_obj = src_result.scalar_one_or_none()
            if not src_obj:
                src_obj = LeadSource(name=source_name, priority="low")
                db.add(src_obj)
                await db.flush()
            sources_cache[source_name] = src_obj.id
            
        # Create Lead
        new_lead = Lead(
            name=incoming_lead.name,
            email=incoming_lead.email,
            phone_number=incoming_lead.phone_number,
            profession=incoming_lead.profession,
            address=incoming_lead.address,
            dob=incoming_lead.dob,
            source_id=sources_cache[source_name],
            status=LeadStatus.unassigned,
            assigned_rep_id=None,
        )
        db.add(new_lead)
        await db.flush()
        
        # Timeline Note
        created_meta = {"created_by": "External Scraper", "lead_name": new_lead.name}
        if incoming_lead.note:
            created_meta["note"] = incoming_lead.note.strip()
            
        db.add(LeadTimeline(
            lead_id=new_lead.id,
            user_id=None,
            event_type="lead_created",
            event_metadata=created_meta,
        ))
        
        background_tasks.add_task(trigger_ai_analysis_background, new_lead.id)
        
        inserted_count += 1
        inserted_leads.append(new_lead.id)
        
    await db.commit()
    
    return ReraIngestResponse(
        inserted_count=inserted_count,
        skipped_count=skipped_count,
        inserted_leads=inserted_leads,
        skipped_details=skipped_details
    )


