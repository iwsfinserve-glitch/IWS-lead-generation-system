"""
Task routes — CRUD with background Google Tasks sync.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, Query
from sqlalchemy import select, or_, case, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.db.base import User, Task, Lead, LeadTimeline
from app.schemas.task import TaskCreate, TaskRead, TaskUpdate, TaskSelfCreate, TaskPage
from app.api.dependencies import get_current_user, require_roles
from app.api.lead_access import ensure_can_view_lead
from app.services.google_sync import sync_task_to_google, delete_google_task

router = APIRouter(prefix="/tasks", tags=["Tasks"])

PRIORITY_RANK = case({"high": 0, "medium": 1, "low": 2}, value=Task.priority, else_=1)
TASK_ORDER = (
    case((Task.status == "needsAction", 0), else_=1),
    Task.due.asc().nulls_last(),
    Task.end_time.asc().nulls_last(),
    PRIORITY_RANK,
    Task.assigned_on.desc(),
)


async def _check_task_lead(db: AsyncSession, lead_id: int | None, current_user: User) -> None:
    """A task may point at a lead only if the lead exists and, for sales reps, is assigned to them."""
    if lead_id is None:
        return
    lead = (await db.execute(select(Lead).where(Lead.id == lead_id))).scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if current_user.is_sales_rep and lead.assigned_rep_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only add tasks for leads assigned to you")
    await ensure_can_view_lead(db, lead, current_user)


async def _task_owner(db: AsyncSession, task: Task, current_user: User) -> User:
    """The user whose Google Tasks holds this task: the person it is assigned to, not whoever clicked.
    (Before, a manager's task for an RM landed in the manager's Google Tasks, and the RM's "done" then
    tried to update it in the wrong account.)"""
    if task.user_id == current_user.id:
        return current_user
    return await db.get(User, task.user_id) or current_user


async def _create_task_record(
    *,
    user_id: int,
    assigned_by: int,
    title: str,
    notes: str | None,
    due: datetime | None,
    end_time: datetime | None,
    background_tasks: BackgroundTasks,
    db: AsyncSession,
    current_user: User,
    lead_id: int | None = None,
    priority: str = "medium",
) -> TaskRead:
    """Shared helper that creates a Task record and optionally syncs to Google."""
    task = Task(
        user_id=user_id,
        assigned_by=assigned_by,
        lead_id=lead_id,
        priority=priority,
        title=title,
        notes=notes,
        due=due,
        end_time=end_time,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    owner = await _task_owner(db, task, current_user)
    if owner.google_refresh_token:
        background_tasks.add_task(sync_task_to_google, owner, task, "create")

    return TaskRead.from_orm_task(task)


TASK_STATUSES = ("needsAction", "completed", "cancelled")


async def _check_client_visible(db: AsyncSession, lead_id: int | None, current_user: User) -> None:
    """Asking for one client's tasks: the client must exist and be visible to the user (app.api.lead_access)."""
    if lead_id is None:
        return
    lead = (await db.execute(select(Lead).where(Lead.id == lead_id))).scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    await ensure_can_view_lead(db, lead, current_user)


def _visible_tasks(query, current_user: User, user_id: int | None, lead_id: int | None):
    """Who sees which tasks (shared by GET / and GET /page). Reps see their own; others see the tasks
    of `user_id` if given; on a client's page (lead_id, checked by _check_client_visible) every task on
    that client; otherwise the ones assigned to or by them."""
    if current_user.is_sales_rep:
        query = query.where(Task.user_id == current_user.id)
    elif lead_id is not None and user_id is None:
        pass  # the client's page: all of its tasks, whoever they are assigned to
    elif user_id is not None:
        query = query.where(Task.user_id == user_id)
    else:
        query = query.where(or_(Task.user_id == current_user.id, Task.assigned_by == current_user.id))
    if lead_id is not None:
        query = query.where(Task.lead_id == lead_id)
    return query


@router.get("/page", response_model=TaskPage)
async def list_tasks_page(
    status_filter: str = Query("needsAction", alias="status", pattern=r"^(needsAction|completed|cancelled)$"),
    skip: int = Query(0, ge=0),
    limit: int = Query(15, ge=1, le=100),
    user_id: int | None = Query(None),
    lead_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """One page of the Tasks page's tab, plus how many tasks each tab holds.

    Replaces loading up to 500 tasks into the browser (which also hid completed and cancelled tasks
    once there were more than 500). Pending: nearest due date first, then priority. Completed and
    cancelled: most recent first.
    """
    await _check_client_visible(db, lead_id, current_user)
    count_rows = await db.execute(
        _visible_tasks(select(Task.status, func.count(Task.id)), current_user, user_id, lead_id).group_by(Task.status)
    )
    counts = {s: 0 for s in TASK_STATUSES}
    counts.update({row[0]: row[1] for row in count_rows.all()})

    query = _visible_tasks(select(Task), current_user, user_id, lead_id).where(Task.status == status_filter)
    if status_filter == "completed":
        order = (Task.completed_at.desc().nulls_last(), Task.id.desc())
    elif status_filter == "cancelled":
        order = (Task.cancelled_at.desc().nulls_last(), Task.id.desc())
    else:
        order = (*TASK_ORDER, Task.id.desc())
    rows = (await db.execute(query.order_by(*order).offset(skip).limit(limit))).scalars().all()
    return TaskPage(items=[TaskRead.from_orm_task(t) for t in rows], total=counts.get(status_filter, 0),
                    skip=skip, limit=limit, counts=counts)


@router.get("/", response_model=list[TaskRead])
async def list_tasks(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    user_id: int | None = Query(None),
    lead_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List tasks. When user_id is not provided, users see only tasks created by or assigned to them.
    lead_id narrows the list to one client's tasks, within the same visibility rules."""
    await _check_client_visible(db, lead_id, current_user)
    query = _visible_tasks(select(Task), current_user, user_id, lead_id)
    # Pending first; then the nearest due date (tasks without one last); then high > medium > low priority.
    query = query.order_by(*TASK_ORDER).offset(skip).limit(limit)
    result = await db.execute(query)
    return [TaskRead.from_orm_task(t) for t in result.scalars().all()]


@router.post("/", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a task and assign it to a user."""
    if current_user.is_sales_rep and payload.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Sales reps can only create tasks for themselves")

    target = await db.execute(select(User).where(User.id == payload.user_id))
    target_user = target.scalar_one_or_none()
    if not target_user:
        raise HTTPException(status_code=404, detail="Assigned user not found")

    if current_user.is_manager_or_above and not current_user.is_admin:
        if payload.user_id != current_user.id and target_user.manager_id != current_user.id:
            raise HTTPException(status_code=403, detail="Managers can only assign tasks to their direct reports")

    await _check_task_lead(db, payload.lead_id, current_user)
    return await _create_task_record(
        user_id=payload.user_id,
        assigned_by=current_user.id,
        lead_id=payload.lead_id,
        priority=payload.priority,
        title=payload.title,
        notes=payload.notes,
        due=payload.due,
        end_time=payload.end_time,
        background_tasks=background_tasks,
        db=db,
        current_user=current_user,
    )


@router.post("/self", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
async def create_self_task(
    payload: TaskSelfCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a task assigned to the current user (self-assignment)."""
    await _check_task_lead(db, payload.lead_id, current_user)
    return await _create_task_record(
        user_id=current_user.id,
        assigned_by=current_user.id,
        lead_id=payload.lead_id,
        priority=payload.priority,
        title=payload.title,
        notes=payload.notes,
        due=payload.due,
        end_time=payload.end_time,
        background_tasks=background_tasks,
        db=db,
        current_user=current_user,
    )


@router.patch("/{task_id}", response_model=TaskRead)
async def update_task(
    task_id: int,
    payload: TaskUpdate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a task. Sets completed_at when status changes to 'completed'."""
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if current_user.is_sales_rep and task.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own tasks")

    # Reps cannot change due date or end time on tasks assigned by someone else
    if (current_user.is_sales_rep
            and ("due" in payload.model_dump(exclude_unset=True) or "end_time" in payload.model_dump(exclude_unset=True))
            and task.assigned_by is not None
            and task.assigned_by != current_user.id):
        raise HTTPException(
            status_code=403,
            detail="You cannot change the due date or end time on a manager-assigned task. "
                   "Please submit a due date change request instead.",
        )

    update_data = payload.model_dump(exclude_unset=True)
    old_status = task.status
    cancel_reason = (update_data.pop("cancel_reason", None) or "").strip()
    outcome = (update_data.pop("outcome", None) or "").strip() or None
    outcome_type = update_data.pop("outcome_type", None)

    if update_data.get("lead_id") is not None:
        await _check_task_lead(db, update_data["lead_id"], current_user)

    new_status = update_data.get("status")
    if new_status == "cancelled" and old_status != "cancelled":
        if len(cancel_reason) < 3:
            raise HTTPException(status_code=422, detail="Please give a reason for cancelling the task.")
        if (current_user.is_sales_rep and task.assigned_by is not None
                and task.assigned_by != current_user.id):
            raise HTTPException(
                status_code=403,
                detail="This task was assigned by your manager. Ask them to cancel it, or request an extension.",
            )
        task.cancelled_at = datetime.now(timezone.utc)
        task.cancel_reason = cancel_reason
        task.completed_at = None
    elif new_status == "needsAction" and old_status == "cancelled":
        # Same rule as cancelling: a manager-assigned task is reopened by the manager.
        if (current_user.is_sales_rep and task.assigned_by is not None
                and task.assigned_by != current_user.id):
            raise HTTPException(
                status_code=403,
                detail="This task was assigned by your manager. Ask them to reopen it.",
            )
        task.cancelled_at = None
        task.cancel_reason = None

    for field, value in update_data.items():
        setattr(task, field, value)

    if "end_time" in update_data:
        task.end_time_notified = False

    if "status" in update_data and update_data["status"] == "completed" and old_status != "completed":
        task.completed_at = datetime.now(timezone.utc)
    elif "status" in update_data and update_data["status"] == "needsAction":
        task.completed_at = None

    # A client's task, done or cancelled, goes on the client's Activity (client profile mock-up), with
    # what happened if the person said, so there is no second entry to make.
    if task.lead_id and new_status in ("completed", "cancelled") and new_status != old_status:
        meta = {"task_id": task.id, "title": task.title, "by": current_user.name}
        if new_status == "completed":
            event = "task_completed"
            if outcome:
                meta.update(outcome=outcome, outcome_type=outcome_type or "note")
        else:
            event = "task_cancelled"
            meta["reason"] = task.cancel_reason
        db.add(LeadTimeline(lead_id=task.lead_id, user_id=current_user.id, event_type=event, event_metadata=meta))

    await db.commit()
    await db.refresh(task)

    owner = await _task_owner(db, task, current_user)
    if owner.google_refresh_token and task.google_task_id:
        background_tasks.add_task(sync_task_to_google, owner, task, "update")

    return TaskRead.from_orm_task(task)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a task and remove from Google Tasks."""
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if current_user.is_sales_rep and task.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only delete your own tasks")

    google_task_id = task.google_task_id
    owner = current_user
    if task.user_id != current_user.id:
        owner_res = await db.execute(select(User).where(User.id == task.user_id))
        owner = owner_res.scalar_one_or_none() or current_user

    await db.delete(task)
    await db.commit()

    if owner.google_refresh_token and google_task_id:
        background_tasks.add_task(delete_google_task, owner, google_task_id)

