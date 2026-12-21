"""
test_task_priority.py — task priority (high | medium | low) and the task list order.

Covers:
- priority defaults to medium; can be set on create; invalid values are refused
- priority can be changed with PATCH (also by a rep on their own task)
- list order: pending first, nearest due date first (no due date last), then high > medium > low
"""

import pytest
from datetime import datetime, timedelta, timezone

from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


def day(offset: int) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


class TestTaskPriority:
    async def test_default_is_medium(self, client, sales_rep_token):
        res = await client.post("/api/v1/tasks/self", headers=auth_headers(sales_rep_token), json={"title": "Plain task"})
        assert res.status_code == 201, res.text
        assert res.json()["priority"] == "medium"

    async def test_create_with_high_priority(self, client, admin_token, sales_rep_user):
        res = await client.post("/api/v1/tasks/", headers=auth_headers(admin_token), json={
            "user_id": sales_rep_user.id, "title": "Touchy client", "priority": "high",
        })
        assert res.status_code == 201, res.text
        assert res.json()["priority"] == "high"

    async def test_invalid_priority_is_refused(self, client, sales_rep_token):
        res = await client.post("/api/v1/tasks/self", headers=auth_headers(sales_rep_token), json={
            "title": "Bad priority", "priority": "urgent!!",
        })
        assert res.status_code == 422

    async def test_rep_can_change_priority_of_own_task(self, client, sales_rep_token):
        h = auth_headers(sales_rep_token)
        task = (await client.post("/api/v1/tasks/self", headers=h, json={"title": "Change me"})).json()
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=h, json={"priority": "low"})
        assert res.status_code == 200, res.text
        assert res.json()["priority"] == "low"


class TestTaskOrder:
    async def test_pending_by_due_date_then_priority(self, client, sales_rep_token):
        h = auth_headers(sales_rep_token)

        async def add(title, due=None, priority="medium"):
            body = {"title": title, "priority": priority}
            if due:
                body["due"] = due
            res = await client.post("/api/v1/tasks/self", headers=h, json=body)
            assert res.status_code == 201, res.text
            return res.json()["id"]

        # created in a deliberately mixed-up order
        await add("no due date", None, "high")
        await add("in 5 days", day(5), "low")
        await add("tomorrow, low", day(1), "low")
        done_id = await add("finished one", day(0), "high")
        await add("tomorrow, high", day(1), "high")
        await add("in 2 days", day(2), "medium")
        await client.patch(f"/api/v1/tasks/{done_id}", headers=h, json={"status": "completed"})

        titles = [t["title"] for t in (await client.get("/api/v1/tasks/", headers=h)).json()]
        assert titles == [
            "tomorrow, high", "tomorrow, low", "in 2 days", "in 5 days", "no due date",  # pending
            "finished one",                                                              # completed last
        ]
