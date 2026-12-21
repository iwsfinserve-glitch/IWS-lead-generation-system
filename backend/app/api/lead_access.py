"""
Who may see which leads (IWS decisions B1 and B2, December 2026).

- Admin and Back Office: every lead.
- Manager: their own leads, their team's leads (users whose manager_id is the manager), and unassigned leads.
- Sales rep (CRM Executive): their own leads and unassigned leads, so they can claim them.

Every place that returns leads or a lead's details asks this module, so a rule changes in one place.
A lead someone may not see is answered with 403 "assigned to another team" (never its details).
"""

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import Lead
from app.models.user import User
from app.models.enums import UserRole


def sees_all_leads(user: User) -> bool:
    return user.role in (UserRole.admin, UserRole.back_office)


def visible_leads_condition(user: User):
    """A WHERE condition limiting a Lead query to what `user` may see, or None for no limit."""
    if sees_all_leads(user):
        return None
    if user.role == UserRole.manager:
        team = select(User.id).where(User.manager_id == user.id)
        return or_(Lead.assigned_rep_id.is_(None), Lead.assigned_rep_id == user.id, Lead.assigned_rep_id.in_(team))
    return or_(Lead.assigned_rep_id.is_(None), Lead.assigned_rep_id == user.id)


def limit_to_visible(query, user: User):
    """Apply visible_leads_condition to a query that selects from Lead."""
    cond = visible_leads_condition(user)
    return query if cond is None else query.where(cond)


async def can_view_lead(db: AsyncSession, lead: Lead, user: User) -> bool:
    if sees_all_leads(user) or lead.assigned_rep_id is None or lead.assigned_rep_id == user.id:
        return True
    if user.role == UserRole.manager:
        owner_manager = (await db.execute(select(User.manager_id).where(User.id == lead.assigned_rep_id))).scalar_one_or_none()
        return owner_manager == user.id
    return False


async def ensure_can_view_lead(db: AsyncSession, lead: Lead, user: User) -> None:
    if not await can_view_lead(db, lead, user):
        raise HTTPException(status_code=403, detail="This lead is assigned to someone outside your team.")
