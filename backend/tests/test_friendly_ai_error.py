"""Staff see a plain AI error; the technical one stays in the server log."""
from app.ai.config import AISettings
from app.ai.exceptions import AIRateLimitError, AIServiceError, friendly_ai_error
from app.services.ai_report_generator import AIReportError


def _wrapped(inner: Exception) -> AIReportError:
    try:
        try:
            raise inner
        except Exception as exc:
            raise AIReportError(f"AI report generation failed for lead 'X': {exc}") from exc
    except AIReportError as outer:
        return outer


def test_retired_model_message_is_plain():
    err = _wrapped(AIServiceError(
        "Gemini SDK call failed: 404 NOT_FOUND. This model models/gemini-2.5-flash "
        "is no longer available to new users."))
    msg = friendly_ai_error(err)
    assert "server setting" in msg and "admin" in msg
    assert "NOT_FOUND" not in msg and "gemini" not in msg.lower()


def test_rate_limit_message():
    msg = friendly_ai_error(_wrapped(AIRateLimitError("Gemini rate limit exceeded: 429")))
    assert "usage limit" in msg and "unavailable" in msg


def test_other_failure_message():
    msg = friendly_ai_error(AIServiceError("timeout"))
    assert "try again" in msg and "timeout" not in msg


def test_default_model_is_not_retired():
    s = AISettings(_env_file=None)
    assert s.AI_MODEL_NAME != "gemini-2.5-flash"
    assert s.AI_REPORT_MODEL_NAME != "gemini-2.5-flash"
