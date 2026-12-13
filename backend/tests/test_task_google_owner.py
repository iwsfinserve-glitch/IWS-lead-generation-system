"""
test_task_google_owner.py — a task syncs to the Google Tasks of the person it is assigned to.

Before: a manager's task for an RM was created in the manager's Google Tasks, and the RM marking it done
tried to update it in the wrong account. Now create and update use the task owner's Google account,
the way delete already did. Google itself is mocked; we check whose account the sync is given.
"""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import update

from app.db.base import Task
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def team(db_session, manager_user, sales_rep_user):
    sales_rep_user.manager_id = manager_user.id
    manager_user.google_refresh_token = "fake-manager-token"
    sales_rep_user.google_refresh_token = "fake-rep-token"
    await db_session.commit()
    return manager_user.id, sales_rep_user.id


async def test_manager_task_syncs_to_rep_google_both_ways(client, manager_token, sales_rep_token, team, db_session):
    manager_id, rep_id = team
    with patch("app.api.v1.tasks.sync_task_to_google", new_callable=AsyncMock) as sync:
        res = await client.post("/api/v1/tasks/", headers=auth_headers(manager_token),
                                json={"title": "Call the client back", "user_id": rep_id})
        assert res.status_code == 201, res.text
        owner, _task, action = sync.call_args.args
        assert (owner.id, action) == (rep_id, "create")

        task_id = res.json()["id"]
        await db_session.execute(update(Task).where(Task.id == task_id).values(google_task_id="g-1"))
        await db_session.commit()
        sync.reset_mock()
        res = await client.patch(f"/api/v1/tasks/{task_id}", headers=auth_headers(sales_rep_token), json={"status": "completed"})
        assert res.status_code == 200, res.text
        owner, _task, action = sync.call_args.args
        assert (owner.id, action) == (rep_id, "update")


async def test_rep_without_google_is_not_synced_into_managers(client, manager_token, team, db_session, sales_rep_user):
    _, rep_id = team
    sales_rep_user.google_refresh_token = None
    await db_session.commit()
    with patch("app.api.v1.tasks.sync_task_to_google", new_callable=AsyncMock) as sync:
        res = await client.post("/api/v1/tasks/", headers=auth_headers(manager_token),
                                json={"title": "Prepare the review", "user_id": rep_id})
        assert res.status_code == 201, res.text
        sync.assert_not_called()
