"""
test_not_configured.py — clear messages when Google or Gemini keys are missing on the server.

- No Gemini key: AI endpoints answer 503 with code AI_NOT_CONFIGURED and a plain message (not "Internal server error").
- No Google keys: /auth/google/status says google_configured = false, so the page can explain instead of
  offering a Connect button that cannot work.
"""

import pytest

from app.ai.client import AIClient, get_ai_client
from app.core.config import settings
from app.main import app
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio


async def test_ai_without_key_says_so(client, manager_token, sample_lead):
    app.dependency_overrides[get_ai_client] = lambda: AIClient(api_key="")
    try:
        res = await client.post(f"/api/v1/leads/{sample_lead.id}/ai/score", headers=auth_headers(manager_token))
    finally:
        app.dependency_overrides.pop(get_ai_client, None)
    assert res.status_code == 503, res.text
    body = res.json()
    assert body["code"] == "AI_NOT_CONFIGURED" and "Gemini key" in body["detail"]


async def test_google_status_reports_missing_keys(client, sales_rep_token, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    body = (await client.get("/api/v1/auth/google/status", headers=auth_headers(sales_rep_token))).json()
    assert body["google_configured"] is False
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "secret")
    body = (await client.get("/api/v1/auth/google/status", headers=auth_headers(sales_rep_token))).json()
    assert body["google_configured"] is True
