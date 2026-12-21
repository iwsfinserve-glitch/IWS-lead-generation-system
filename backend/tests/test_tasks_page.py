"""
test_tasks_page.py — GET /tasks/page: one tab of the Tasks page at a time, with counts for every tab.

Covers: counts per status, paging (no overlaps or gaps), pending order (nearest due date first),
completed and cancelled newest first, who sees which tasks (rep / manager / user_id), the limit cap,
and an unknown status being refused.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.models.interaction import Task
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio

URL = "/api/v1/tasks/page"


@pytest.fixture
async def tasks(db_session, sales_rep_user, manager_user):
    sales_rep_user.manager_id = manager_user.id
    now = datetime.now(timezone.utc)
    today = date.today()
    rows = []
    # 23 pending for the rep, due on different days (given out of order)
    for i in range(23):
        rows.append(Task(user_id=sales_rep_user.id, assigned_by=sales_rep_user.id, title=f"Pending {i:02d}",
                         due=today + timedelta(days=(i * 7) % 23)))
    for i in range(4):
        rows.append(Task(user_id=sales_rep_user.id, assigned_by=sales_rep_user.id, title=f"Done {i}",
                         status="completed", completed_at=now - timedelta(days=i)))
    for i in range(2):
        rows.append(Task(user_id=sales_rep_user.id, assigned_by=sales_rep_user.id, title=f"Dropped {i}",
                         status="cancelled", cancelled_at=now - timedelta(hours=i), cancel_reason="No longer needed"))
    # the manager's own task: not the rep's
    rows.append(Task(user_id=manager_user.id, assigned_by=manager_user.id, title="Manager's own"))
    db_session.add_all(rows)
    await db_session.commit()


class TestTasksPage:
    async def test_counts_and_first_page(self, client, sales_rep_token, tasks):
        res = await client.get(URL, headers=auth_headers(sales_rep_token))
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["counts"] == {"needsAction": 23, "completed": 4, "cancelled": 2}
        assert body["total"] == 23 and len(body["items"]) == 15
        dues = [t["due"] for t in body["items"]]
        assert dues == sorted(dues)
        assert all(t["status"] == "needsAction" for t in body["items"])

    async def test_pages_cover_everything_once(self, client, sales_rep_token, tasks):
        h = auth_headers(sales_rep_token)
        first = (await client.get(URL, headers=h, params={"limit": 15})).json()["items"]
        second = (await client.get(URL, headers=h, params={"limit": 15, "skip": 15})).json()["items"]
        ids = [t["id"] for t in first + second]
        assert len(second) == 8 and len(set(ids)) == 23

    async def test_completed_and_cancelled_newest_first(self, client, sales_rep_token, tasks):
        h = auth_headers(sales_rep_token)
        done = (await client.get(URL, headers=h, params={"status": "completed"})).json()
        assert [t["title"] for t in done["items"]] == ["Done 0", "Done 1", "Done 2", "Done 3"]
        dropped = (await client.get(URL, headers=h, params={"status": "cancelled"})).json()
        assert [t["title"] for t in dropped["items"]] == ["Dropped 0", "Dropped 1"]
        assert dropped["total"] == 2

    async def test_rep_sees_only_own_even_with_user_id(self, client, sales_rep_token, manager_user, tasks):
        res = await client.get(URL, headers=auth_headers(sales_rep_token), params={"user_id": manager_user.id})
        assert res.json()["counts"]["needsAction"] == 23

    async def test_manager_sees_own_or_chosen_user(self, client, manager_token, sales_rep_user, tasks):
        h = auth_headers(manager_token)
        own = (await client.get(URL, headers=h)).json()
        assert own["counts"] == {"needsAction": 1, "completed": 0, "cancelled": 0}
        rep = (await client.get(URL, headers=h, params={"user_id": sales_rep_user.id})).json()
        assert rep["counts"]["needsAction"] == 23

    async def test_limit_is_capped_and_status_checked(self, client, sales_rep_token, tasks):
        h = auth_headers(sales_rep_token)
        assert (await client.get(URL, headers=h, params={"limit": 500})).status_code == 422
        assert (await client.get(URL, headers=h, params={"status": "done"})).status_code == 422
