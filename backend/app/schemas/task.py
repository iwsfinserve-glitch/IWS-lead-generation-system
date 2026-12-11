"""
Pydantic schemas for Task operations.
"""

from datetime import date, datetime, timezone
from pydantic import BaseModel, Field, field_validator


class TaskCreate(BaseModel):
    user_id: int
    title: str = Field(..., min_length=1, max_length=500)
    lead_id: int | None = None
    priority: str = Field("medium", pattern=r"^(high|medium|low)$")
    notes: str | None = None
    due: date | None = None
    end_time: datetime | None = None

    @field_validator("end_time")
    @classmethod
    def validate_end_time(cls, v: datetime | None) -> datetime | None:
        if v and v < datetime.now(timezone.utc):
            raise ValueError("end_time cannot be in the past")
        return v


class TaskRead(BaseModel):
    id: int
    user_id: int
    assigned_by: int | None
    title: str
    notes: str | None
    status: str
    priority: str = "medium"
    assigned_on: datetime
    due: date | None
    end_time: datetime | None = None
    end_time_notified: bool = False
    completed_at: datetime | None
    google_task_id: str | None
    last_synced_at: datetime | None
    user_name: str | None = None
    assigned_by_name: str | None = None
    lead_id: int | None = None
    lead_name: str | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None

    model_config = {"from_attributes": True}

    @classmethod
    def from_orm_task(cls, task) -> "TaskRead":
        return cls(
            id=task.id,
            user_id=task.user_id,
            assigned_by=task.assigned_by,
            title=task.title,
            notes=task.notes,
            status=task.status,
            priority=task.priority or "medium",
            assigned_on=task.assigned_on,
            due=task.due,
            end_time=task.end_time,
            end_time_notified=task.end_time_notified,
            completed_at=task.completed_at,
            google_task_id=task.google_task_id,
            last_synced_at=task.last_synced_at,
            user_name=task.user.name if task.user else None,
            assigned_by_name=task.assigner.name if task.assigner else None,
            lead_id=task.lead_id,
            lead_name=task.lead.name if task.lead else None,
            cancelled_at=task.cancelled_at,
            cancel_reason=task.cancel_reason,
        )


class TaskUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=500)
    notes: str | None = None
    status: str | None = Field(None, pattern=r"^(needsAction|completed|cancelled)$")
    priority: str | None = Field(None, pattern=r"^(high|medium|low)$")
    lead_id: int | None = None
    cancel_reason: str | None = Field(None, max_length=500)
    due: date | None = None
    end_time: datetime | None = None
    # "Done → what happened?" (client profile mock-up): saved to the client's Activity with the task
    outcome: str | None = Field(None, max_length=500)
    outcome_type: str | None = Field(None, pattern=r"^(meeting|call|whatsapp|email|note)$")

    @field_validator("end_time")
    @classmethod
    def validate_end_time(cls, v: datetime | None) -> datetime | None:
        if v and v < datetime.now(timezone.utc):
            raise ValueError("end_time cannot be in the past")
        return v


class TaskSelfCreate(BaseModel):
    """Schema for reps creating tasks assigned to themselves."""
    title: str = Field(..., min_length=1, max_length=500)
    lead_id: int | None = None
    priority: str = Field("medium", pattern=r"^(high|medium|low)$")
    notes: str | None = None
    due: date | None = None
    end_time: datetime | None = None

    @field_validator("end_time")
    @classmethod
    def validate_end_time(cls, v: datetime | None) -> datetime | None:
        if v and v < datetime.now(timezone.utc):
            raise ValueError("end_time cannot be in the past")
        return v


class TaskPage(BaseModel):
    """One page of tasks with one status, the total with that status, and counts for every status."""
    items: list[TaskRead]
    total: int
    skip: int
    limit: int
    counts: dict[str, int]
